//! One wire grammar for the CLI, profiles and service replies.
//! Reject duplicate members before constructing a JSON map, including nested objects.
use crate::Failure;
use serde::de::{self, Deserialize, Deserializer, MapAccess, SeqAccess, Visitor};
use serde_json::{Map, Value};
use std::fmt;

pub(crate) const LIMIT: u64 = 2 * 1024 * 1024;

struct Wire(Value);

impl<'de> Deserialize<'de> for Wire {
    fn deserialize<D: Deserializer<'de>>(decoder: D) -> Result<Self, D::Error> {
        decoder.deserialize_any(Strict)
    }
}

struct Strict;
impl<'de> Visitor<'de> for Strict {
    type Value = Wire;
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("integer JSON without duplicate members")
    }
    fn visit_map<A: MapAccess<'de>>(self, mut entries: A) -> Result<Wire, A::Error> {
        let mut result = Map::new();
        while let Some(key) = entries.next_key::<String>()? {
            if result.contains_key(&key) {
                return Err(de::Error::custom("duplicate member"));
            }
            result.insert(key, entries.next_value::<Wire>()?.0);
        }
        Ok(Wire(Value::Object(result)))
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut items: A) -> Result<Wire, A::Error> {
        let mut result = Vec::new();
        while let Some(Wire(value)) = items.next_element()? {
            result.push(value);
        }
        Ok(Wire(Value::Array(result)))
    }
    fn visit_i64<E>(self, v: i64) -> Result<Wire, E> {
        Ok(Wire(v.into()))
    }
    fn visit_u64<E>(self, v: u64) -> Result<Wire, E> {
        Ok(Wire(v.into()))
    }
    fn visit_bool<E>(self, v: bool) -> Result<Wire, E> {
        Ok(Wire(v.into()))
    }
    fn visit_unit<E>(self) -> Result<Wire, E> {
        Ok(Wire(Value::Null))
    }
    fn visit_str<E>(self, v: &str) -> Result<Wire, E> {
        Ok(Wire(v.into()))
    }
}

pub fn decode_message(bytes: &[u8]) -> Result<Value, Failure> {
    if bytes.len() as u64 > LIMIT {
        return Err(Failure::at(
            "input",
            "message_limit",
            "Use a bounded DAG or response.",
        ));
    }
    serde_json::from_slice::<Wire>(bytes)
        .map(|wire| wire.0)
        .map_err(|_| Failure::invalid())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strict_at_every_depth() {
        for bad in [
            r#"{"n":0,"n":1}"#,
            r#"{"a":[{"b":0,"\u0062":1}]}"#,
            "3.0",
            "1e1",
            "null true",
        ] {
            assert!(decode_message(bad.as_bytes()).is_err());
        }
        assert_eq!(
            decode_message(br#"{"a":[true,false,-1,null,"x"]}"#).unwrap()["a"][2],
            -1
        );
    }
}
