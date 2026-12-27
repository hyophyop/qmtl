use serde_json::{Value, json};

#[derive(Debug, Eq, PartialEq, Clone)]
pub struct Tags(Vec<String>);

#[derive(Debug, Eq, PartialEq)]
pub struct InvalidTags;

impl Tags {
    pub fn new(input: &[&str]) -> Result<Self, InvalidTags> {
        if input.is_empty()
            || input
                .iter()
                .any(|s| s.is_empty() || s.trim() != *s || s.chars().count() > 80)
        {
            return Err(InvalidTags);
        }
        let mut tags: Vec<String> = input.iter().map(|s| String::from(*s)).collect();
        tags.sort();
        tags.dedup();
        Ok(Self(tags))
    }
}

#[derive(Debug, Clone, Copy, Eq, PartialEq)]
pub enum Field {
    Ask,
    Bid,
}

impl Field {
    pub(crate) fn source(self) -> &'static str {
        match self {
            Self::Ask => "quote.ask",
            Self::Bid => "quote.bid",
        }
    }
    pub(crate) fn name(self) -> &'static str {
        match self {
            Field::Ask => "ask",
            Field::Bid => "bid",
        }
    }
}

/// Version 1 has one typed quote source per declaration. Deployments and
/// credentials are session inputs, and cannot be put into a graph.
#[derive(Debug, Eq, PartialEq, Clone)]
pub enum Dag {
    PublishDemo { tags: Tags },
    ObserveThree { tags: Tags, lhs: Field, rhs: Field },
}

impl Dag {
    pub fn publish_demo(tags: Tags) -> Self {
        Self::PublishDemo { tags }
    }
    pub fn observe_three(tags: Tags, lhs: Field, rhs: Field) -> Self {
        Self::ObserveThree { tags, lhs, rhs }
    }
    pub fn wire(&self) -> Value {
        match self {
            Self::PublishDemo { tags } => json!({
                "ir":1,
                "source":{"op":"market@1","provider":"demo","instrument":"BTC","type":"quote_ticks"},
                "output":{"op":"publish@1","tags":tags.0,"storage":"questdb@1"}
            }),
            Self::ObserveThree { tags, lhs, rhs } => json!({
                "ir":1,
                "source":{"op":"tag_query@1","tags":tags.0,"type":"quote_ticks","match":"all",
                          "expect":"one","membership":"fixed"},
                "output":{"op":"observe@1",
                    "spread":{"op":"subtract_ticks@1","ports":[["lhs",lhs.name()],["rhs",rhs.name()]]},
                    "mean":{"op":"mean@1","input":"spread","last":3}}
            }),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn invalid_or_redundant_tags() {
        assert_eq!(Tags::new(&[]), Err(InvalidTags));
        assert_eq!(Tags::new(&[" quote"]), Err(InvalidTags));
        assert_eq!(
            Tags::new(&["quote", "demo", "quote"]),
            Tags::new(&["demo", "quote"])
        );
    }
}
