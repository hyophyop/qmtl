{-# LANGUAGE OverloadedStrings #-}
module CompositionWire (body, encodeBody) where

import Control.Monad (unless,when)
import Data.Aeson
import qualified Data.Aeson.KeyMap as KM
import Data.Aeson.Types (Parser)
import Data.Text (Text)
import Qmtl.Strategy.Composition

body :: Object -> Parser Body
body o = do
  unless (all (`elem` ["op","slot","updates","output","expiry","ttl_ms"]) (KM.keys o))
    (fail "unsupported_schema")
  op <- o .: "op" :: Parser Text
  unless (op=="compose@1") (fail "unsupported_operation")
  expiry <- case (KM.lookup "ttl_ms" o,KM.lookup "expiry" o) of
    (Nothing,Nothing) -> pure Nothing
    (Just t,Just effect) -> Just <$> ((,) <$> parseJSON t <*> parseJSON effect)
    _ -> fail "unsupported_trigger"
  changes <- o .: "updates" :: Parser [(Text,Bool,Value)]
  let update (k,v,t) = (,,) k v <$> term 0 t
  Body <$> o .: "slot" <*> traverse update changes <*> (o .: "output" >>= term 0) <*> pure expiry

term :: Int -> Value -> Parser Term
term depth value = do
  when (depth>32) (fail "buffer_limit")
  parts <- parseJSON value
  let child = term (depth+1)
  case parts of
    [String "read",String k] -> pure (Read k)
    [String "previous",String k] -> pure (Previous k)
    [String "next",String k] -> pure (Next k)
    [String "ticks",n] -> Ticks <$> parseJSON n
    [String "lots",n] -> Lots <$> parseJSON n
    [String "bool",Bool b] -> pure (Boolean b)
    [String "rangeTicks@1",bars,count] -> Width <$> child bars <*> parseJSON count
    [String "choose",c,y,n] -> Choose <$> child c <*> child y <*> child n
    [String "bid",String k,p,n] -> Bid k <$> child p <*> child n
    [String "empty"] -> pure Empty
    [String "command",String k] -> pure (Command k)
    [String op,a,b] | op `elem` ["subtractTicks@1","add@1","ge@1","le@1","and@1"] ->
      Binary op <$> child a <*> child b
    String op:_ -> pure (Unknown op)
    _ -> fail "unsupported_schema"

encodeBody :: Body -> Value
encodeBody (Body slot changes result expiry) = object $
  ["op" .= String "compose@1","slot" .= slot,
   "updates" .= [(k,v,encodeTerm t) | (k,v,t)<-changes],"output" .= encodeTerm result]
  ++ case expiry of
    Nothing -> []
    Just (t,effect) -> ["ttl_ms" .= t,"expiry" .= effect]

encodeTerm :: Term -> Value
encodeTerm x = toJSON $ case x of
  Read k -> [String "read",String k]
  Previous k -> [String "previous",String k]
  Next k -> [String "next",String k]
  Ticks n -> [String "ticks",toJSON n]
  Lots n -> [String "lots",toJSON n]
  Boolean b -> [String "bool",Bool b]
  Width port n -> [String "rangeTicks@1",encodeTerm port,toJSON n]
  Binary op a b -> [String op,encodeTerm a,encodeTerm b]
  Choose c y n -> [String "choose",encodeTerm c,encodeTerm y,encodeTerm n]
  Bid k p n -> [String "bid",String k,encodeTerm p,encodeTerm n]
  Empty -> [String "empty"]
  Command k -> [String "command",String k]
  Unknown op -> [String op]
