{-# LANGUAGE OverloadedStrings #-}
module CompositionWire (body, encodeBody, invocation, encodeCell) where

import Control.Monad (unless,when)
import Data.Aeson
import qualified Data.Aeson.KeyMap as KM
import Data.Aeson.Types (Parser,parseMaybe)
import Data.Text (Text)
import qualified Qmtl.Strategy.BarWindow as W
import Qmtl.Strategy.Composition
import Qmtl.Strategy.Definition (Refusal(..))

body :: Object -> Parser (Either Refusal Body)
body o = case KM.lookup "share_calls" o of
  Nothing -> parseBody Separate o
  Just (String "identical@1") | KM.lookup "op" o == Just (String "compose@1") ->
    parseBody Identical o
  _ -> pure (Left (Refusal "unsupported_operation" "share_calls"))

seed :: Text -> Value -> Either Refusal Cell
seed _ (Bool b) = Right (Flag b)
seed name value = case parseMaybe parseJSON value of
  Just [String "ticks",n] -> TickCount <$> amount n
  Just [String "lots",n] -> LotCount <$> amount n
  _ -> invalid
  where
    invalid = Left (Refusal "type_mismatch" name)
    amount n@(Number _) = case parseMaybe parseJSON n of
      Just i -> Right i
      Nothing -> Left (Refusal "overflow" name)
    amount _ = Left (Refusal "type_mismatch" name)

encodeCell :: Cell -> Value
encodeCell (Flag b) = Bool b
encodeCell (TickCount n) = toJSON [String "ticks",toJSON n]
encodeCell (LotCount n) = toJSON [String "lots",toJSON n]

parseBody :: CallPolicy -> Object -> Parser (Either Refusal Body)
parseBody policy o = do
  let allowed keys = unless (all (`elem` ("op":keys)) (KM.keys o)) (fail "unsupported_schema")
  op <- o .: "op" :: Parser Text
  case op of
    "on_close@1" -> do
      allowed ["output"]
      Right . OnClose <$> (o .: "output" >>= term 0)
    "on_either@1" -> do
      allowed ["slot","ttl_ms","output"]
      Right <$> (OnEither <$> o .: "slot" <*> o .: "ttl_ms" <*> (o .: "output" >>= term 0))
    "handle@1" -> do
      allowed ["slot","handler","state","inputs"]
      (ok,px) <- o .: "inputs"
      Right <$> (Handle <$> o .: "slot" <*> o .: "handler" <*> o .: "state" <*> term 0 ok <*> term 0 px)
    "compose@1" -> do
      allowed ["slot","updates","output","expiry","ttl_ms","alignment","reset_on_expiry","share_calls","outputs"]
      expiry <- case (KM.lookup "ttl_ms" o,KM.lookup "expiry" o) of
        (Nothing,Nothing) -> pure Nothing
        (Just t,Just effect) -> Just <$> ((,) <$> parseJSON t <*> parseJSON effect)
        _ -> fail "unsupported_trigger"
      resets <- traverse parseJSON (KM.lookup "reset_on_expiry" o)
      changes <- o .: "updates" :: Parser [(Text,Value,Value)]
      slot <- o .: "slot"
      output <- o .: "output" >>= term 0
      alignment <- traverse parseJSON (KM.lookup "alignment" o)
      outputs <- case KM.lookup "outputs" o of
        Nothing -> pure (Right [])
        Just raw -> case parseMaybe parseJSON raw :: Maybe [(Text,Text,Value)] of
          Nothing -> pure (Left (Refusal "invalid_port" "outputs"))
          Just [] -> pure (Left (Refusal "invalid_port" "outputs"))
          Just rows | length rows>32 -> pure (Left (Refusal "buffer_limit" "outputs"))
                    | otherwise -> sequence <$> traverse readOutput rows
      let update (k,v,t) = do
            expr <- term 0 t
            pure ((\initialValue -> (k,initialValue,expr)) <$> seed k v)
          build rows = Body slot rows output (Expiry expiry resets) alignment policy
      buildRows <- traverse update changes
      pure (build <$> sequence buildRows <*> outputs)
    _ | op `elem` ["target@1","quotes@1","cross@1"] -> fail "unsupported_schema"
      | otherwise -> fail "unsupported_operation"

readOutput :: (Text,Text,Value) -> Parser (Either Refusal (Text,CellUnit,Term))
readOutput (key,unit,raw) = do
  expression <- term 0 raw
  let named u = Right (key,u,expression)
  pure $ case unit of
    "bool" -> named Logical
    "ticks" -> named InTicks
    "lots" -> named InLots
    _ -> Left (Refusal "type_mismatch" key)

outputUnit :: CellUnit -> Text
outputUnit Logical = "bool"
outputUnit InTicks = "ticks"
outputUnit InLots = "lots"

term :: Int -> Value -> Parser Term
term depth value = do
  when (depth>32) (fail "buffer_limit")
  parts <- parseJSON value
  let child = term (depth+1)
  case parts of
    [String "op",spec,arg] -> Invoke <$> parseJSON spec <*> child arg
    [String "read",String k] -> pure (Read k)
    [String "previous",String k] -> pure (Previous k Logical)
    [String "previous",String k,String "ticks"] -> pure (Previous k InTicks)
    [String "previous",String k,String "lots"] -> pure (Previous k InLots)
    String "previous":String k:_ -> pure (InvalidParameter "type_mismatch" k)
    [String "next",String k] -> pure (Next k)
    [String "ticks",n] -> Ticks <$> parseJSON n
    [String "lots",n] -> Lots <$> parseJSON n
    [String "bool",Bool b] -> pure (Boolean b)
    [String "rangeTicks@1",bars,count] -> Width <$> child bars <*> parseJSON count
    [String "rangeTicks@2",_,_] -> pure (InvalidParameter "missing_port" "max_age_ms")
    [String "rangeTicks@2",bars,count,age] -> do
      port <- child bars
      let query = do
            n <- maybe (Left (Refusal "invalid_size" "count")) Right (parseMaybe parseJSON count)
            ms <- maybe (Left (Refusal "invalid_size" "max_age_ms")) Right (parseMaybe parseJSON age)
            W.query n ms
      pure (either (\(Refusal why name) -> InvalidParameter why name) (LimitedWidth port) query)
    [String "choose",c,y,n] -> Choose <$> child c <*> child y <*> child n
    [String "bid",String k,p,n] -> Bid k <$> child p <*> child n
    [String "partial_bid",String k,p,n] -> PartialBid k <$> child p <*> child n
    [String "unchanged"] -> pure Unchanged
    [String "is_fill"] -> pure IsFill
    [String "empty"] -> pure Empty
    [String "command",String k] -> pure (Command k)
    [String op,a,b] | op `elem` ["subtractTicks@1","add@1","ge@1","le@1","and@1"] ->
      Binary op <$> child a <*> child b
    String op:_ -> pure (Unknown op)
    _ -> fail "unsupported_schema"

encodeBody :: Body -> Value
encodeBody (OnClose result) = object ["op" .= String "on_close@1","output" .= encodeTerm result]
encodeBody (OnEither slot ttlMs result) = object
  ["op" .= String "on_either@1","slot" .= slot,"ttl_ms" .= ttlMs,"output" .= encodeTerm result]
encodeBody (Handle slot spec cell ok px) = object
  ["op" .= String "handle@1","slot" .= slot,"handler" .= spec,"state" .= cell,
   "inputs" .= [encodeTerm ok,encodeTerm px]]
encodeBody (Body slot changes result (Expiry expiry resets) alignment policy outputs) = object $
  ["op" .= String "compose@1","slot" .= slot,
   "updates" .= [(k,encodeCell v,encodeTerm t) | (k,v,t)<-changes],"output" .= encodeTerm result]
  ++ ["outputs" .= [(k,outputUnit u,encodeTerm e) | (k,u,e)<-outputs] | not (null outputs)]
  ++ ["alignment" .= label | Just label <- [alignment]]
  ++ ["share_calls" .= String "identical@1" | policy==Identical]
  ++ ["reset_on_expiry" .= names | Just names <- [resets]]
  ++ case expiry of
    Nothing -> []
    Just (t,effect) -> ["ttl_ms" .= t,"expiry" .= effect]

encodeTerm :: Term -> Value
encodeTerm x = toJSON $ case x of
  Invoke spec arg -> [String "op",toJSON spec,encodeTerm arg]
  Read k -> [String "read",String k]
  Previous k Logical -> [String "previous",String k]
  Previous k InTicks -> [String "previous",String k,String "ticks"]
  Previous k InLots -> [String "previous",String k,String "lots"]
  Next k -> [String "next",String k]
  Ticks n -> [String "ticks",toJSON n]
  Lots n -> [String "lots",toJSON n]
  Boolean b -> [String "bool",Bool b]
  IsFill -> [String "is_fill"]
  Width port n -> [String "rangeTicks@1",encodeTerm port,toJSON n]
  LimitedWidth port spec ->
    [String "rangeTicks@2",encodeTerm port,toJSON (W.count spec),toJSON (W.maxAgeMs spec)]
  InvalidParameter why name -> [String why,String name]
  Binary op a b -> [String op,encodeTerm a,encodeTerm b]
  Choose c y n -> [String "choose",encodeTerm c,encodeTerm y,encodeTerm n]
  Bid k p n -> [String "bid",String k,encodeTerm p,encodeTerm n]
  PartialBid k p n -> [String "partial_bid",String k,encodeTerm p,encodeTerm n]
  Unchanged -> [String "unchanged"]
  Empty -> [String "empty"]
  Command k -> [String "command",String k]
  Unknown op -> [String op]

invocation :: Call -> Value
invocation (Unary spec x y) = object
  ["operation" .= spec,"arguments" .= [x],"result" .= y]
invocation (Confirm spec prev input px wanted) = object
  ["operation" .= spec,"arguments" .= (prev,argument,px),"result" .= (eligibleValue input,order)]
  where
    argument = case input of
      Plain ok -> Bool ok
      Ready ok -> toJSON [String "ready",Bool ok]
      MissingMinute end -> toJSON [String "missing",String "closed.minute",toJSON end]
    order = case wanted of
      Clear -> [String "empty"]
      Want price lots -> [String "bid",String "buy",toJSON price,toJSON lots]
