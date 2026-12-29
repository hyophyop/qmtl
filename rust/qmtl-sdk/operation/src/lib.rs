//! Translate a closed Rust function into data. No function pointer or source
//! crosses the boundary. Keep the function in scope for Rust type checking.
#![forbid(unsafe_code)]

use proc_macro::TokenStream;
use quote::quote;
use syn::{
    Error, FnArg, Ident, ItemFn, LitInt, LitStr, Pat, Result, Stmt, Token,
    parse::{Parse, ParseStream},
    parse_macro_input, parse_quote,
    visit::Visit,
};

struct Header {
    name: LitStr,
    version: i64,
}

fn positive(n: &LitInt) -> Result<i64> {
    let value = n.base10_parse::<i64>()?;
    if value > 0 {
        Ok(value)
    } else {
        Err(Error::new_spanned(n, "expected a positive i64"))
    }
}
impl Parse for Header {
    fn parse(input: ParseStream) -> Result<Self> {
        let name: LitStr = input.parse()?;
        let id = name.value();
        let valid = |s: &str| {
            (1..=80).contains(&s.len())
                && s.as_bytes()[0].is_ascii_alphanumeric()
                && s.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
        };
        if !id
            .split_once('.')
            .is_some_and(|(a, b)| valid(a) && valid(b))
        {
            return Err(Error::new_spanned(name, "expected namespace.identifier"));
        }
        input.parse::<Token![,]>()?;
        if input.parse::<Ident>()? != "version" {
            return Err(input.error("expected version"));
        }
        input.parse::<Token![=]>()?;
        let version = positive(&input.parse()?)?;
        Ok(Self { name, version })
    }
}

#[derive(Default)]
struct Numbers(Vec<LitInt>);
impl<'a> Visit<'a> for Numbers {
    fn visit_lit_int(&mut self, n: &'a LitInt) {
        self.0.push(n.clone())
    }
}

fn declare(Header { name, version }: Header, mut f: ItemFn) -> Result<TokenStream> {
    let fail = || {
        Error::new_spanned(
            &f.sig,
            "expected a closed Ticks floor division or a confirmation handler",
        )
    };
    let mut numbers = Numbers::default();
    numbers.visit_block(&f.block);
    let [n] = numbers.0.as_slice() else {
        return Err(fail());
    };
    let parameter = positive(n)?;
    let names = f
        .sig
        .inputs
        .iter()
        .map(|arg| {
            if let FnArg::Typed(t) = arg
                && let Pat::Ident(p) = t.pat.as_ref()
            {
                return Ok(&p.ident);
            }
            Err(fail())
        })
        .collect::<Result<Vec<_>>>()?;
    let id = &f.sig.ident;
    let vis = &f.vis;
    let (expected, ty, ctor, eligibility): (ItemFn, _, _, _) = match names.as_slice() {
        [x] => (
            parse_quote!(#vis fn #id(#x:Ticks)->Result<Ticks>{Ok(Ticks(#x.0.div_euclid(#n)))}),
            quote!(::qmtl::Unary<::qmtl::Ticks,::qmtl::Ticks>),
            quote!(::qmtl::Unary::__floor),
            None,
        ),
        [prev, arg, px] => {
            let [prefix @ .., Stmt::Local(binding), _] = f.block.stmts.as_slice() else {
                return Err(fail());
            };
            let Pat::Ident(p) = &binding.pat else {
                return Err(fail());
            };
            let result = &p.ident;
            if names.contains(&result) {
                return Err(fail());
            }
            match prefix {
                [] => (
                    parse_quote!(#vis fn #id(#prev:bool,#arg:bool,#px:Ticks)->Result<(bool,Full)>{
                        let #result=if #prev && #arg {Full::bid("buy",#px,#n)?}else{Full::empty()};
                        Ok((#arg,#result))
                    }),
                    quote!(::qmtl::Handler),
                    quote!(::qmtl::Handler::__confirm),
                    Some(quote!(::core::primitive::bool)),
                ),
                [Stmt::Local(init)] => {
                    let Pat::TupleStruct(pattern) = &init.pat else {
                        return Err(fail());
                    };
                    let Some(Pat::Ident(local)) = pattern.elems.first() else {
                        return Err(fail());
                    };
                    let ok = &local.ident;
                    if names.contains(&ok) || ok == result {
                        return Err(fail());
                    }
                    (
                        parse_quote!(#vis fn #id(#prev:bool,#arg:Observed<bool>,#px:Ticks)->Result<(bool,Full)>{
                            let Observed::Ready(#ok) = #arg else {
                                return Ok((false,Full::empty()));
                            };
                            let #result=if #prev && #ok {Full::bid("buy",#px,#n)?}else{Full::empty()};
                            Ok((#ok,#result))
                        }),
                        quote!(::qmtl::Handler<::qmtl::Observed<bool>>),
                        quote!(::qmtl::Handler::<::qmtl::Observed<bool>>::__observed),
                        Some(quote!(::qmtl::Observed<::core::primitive::bool>)),
                    )
                }
                _ => return Err(fail()),
            }
        }
        _ => return Err(fail()),
    };
    if f != expected {
        return Err(fail());
    }
    let (args, output, check_ticks) = match eligibility {
        None => (
            quote!(::qmtl::Ticks),
            quote!(::qmtl::Ticks),
            quote!(__qmtl_same_item(&::qmtl::Ticks, &Ticks);),
        ),
        Some(input) => (
            quote!(::core::primitive::bool, #input, ::qmtl::Ticks),
            quote!((::core::primitive::bool, ::qmtl::Full)),
            quote!(),
        ),
    };
    let vis = std::mem::replace(&mut f.vis, syn::Visibility::Inherited);
    Ok(quote! {
        #[allow(non_upper_case_globals)]
        #vis const #id:#ty={
            #f
            let _: fn(#args) -> ::qmtl::Result<#output> = #id;
            {
                // A function pointer would erase the identity of a substituted constructor.
                const fn __qmtl_same_item<F>(_: &F, _: &F) {}
                __qmtl_same_item(&::qmtl::Result::<#output>::Ok, &Ok);
                #check_ticks
            }
            #ctor(#name,#version,#parameter)
        };
    }
    .into())
}

#[proc_macro_attribute]
pub fn operation(attributes: TokenStream, item: TokenStream) -> TokenStream {
    let header = parse_macro_input!(attributes as Header);
    let f = parse_macro_input!(item as ItemFn);
    declare(header, f).unwrap_or_else(|e| e.into_compile_error().into())
}
