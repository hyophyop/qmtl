{-# LANGUAGE OverloadedStrings #-}
module HandoffWire (action, response, errors) where

import Data.Aeson
import qualified Data.Aeson.KeyMap as KM
import Data.Aeson.Types (Parser)
import Data.Text (Text)
import Qmtl.Discovery (Member(..))
import Qmtl.Observation.Handoff
import StrategyWire (strict)

errors :: [Text]
errors = ["eligibility_changed","wrong_policy","invalid_correction","duplicate_trigger","session_changed"]

action :: Object -> Parser (Maybe Action)
action o = do
  kind <- o .: "kind" :: Parser Text
  let stamp keys = do
        strict o (["kind","at","clock","policy"] ++ keys)
        Stamp <$> o .: "clock" <*> o .: "policy" <*> o .: "at"
      source = uncurry Member <$> o .: "member"
      origin (name,version,writer,start,live) = (Member name version,writer,start,live)
  case kind of
    "protect" -> Just <$> (Protect <$> stamp ["name","revision","capacity","sources"]
                        <*> o .: "name" <*> o .: "revision" <*> o .: "capacity"
                        <*> (map origin <$> o .: "sources"))
    "receive" -> do
      at <- stamp ["member","writer","n","time","ticks","corrects"]
      link <- if KM.member "corrects" o then Just <$> o .: "corrects" else pure Nothing
      Just <$> (Receive at <$> source <*> o .: "writer" <*> o .: "n" <*> o .: "time" <*> o .: "ticks" <*> pure link)
    "apply" -> Just <$> (Apply <$> stamp ["member","n"] <*> source <*> o .: "n")
    "recover" -> Just <$> (Recover <$> stamp ["member"] <*> source)
    "freeze" -> Just <$> (Freeze <$> stamp ["trigger","state"] <*> o .: "trigger" <*> o .: "state")
    _ -> pure Nothing

response :: Report -> Value
response (Stopped why) = object ["result" .= why, "observation" .= Null]
response (Report label name revision (Stamp clock policy at) receives applies positions frozen) =
  object ["result" .= label,"observation" .= object
    (["name" .= name, "revision" .= revision, "clock" .= clock, "policy" .= policy, "at" .= at,
      "received" .= receives, "applied" .= applies,
      "positions" .= [(s,v,h,n) | Position (Member s v) _ _ h n _ <- positions],
      "writers" .= [w | Position _ w _ _ _ _ <- positions],
      "history" .= [(s,v,h) | Position (Member s v) _ h _ _ _ <- positions],
      "gaps" .= [(s,v,lo,hi) | Position (Member s v) _ _ _ _ ranges <- positions, (lo,hi) <- ranges]]
      ++ case frozen of
        Nothing -> []
        Just (Frozen trigger state selected) ->
          ["trigger" .= trigger,"state" .= state,
           "selected" .= [(s,v,n,t,x,r,a,k,p) | Selection (Member s v) n t x r a k p _ <- selected],
           "receipt_order" .= [i | Selection _ _ _ _ _ _ _ _ i <- selected]])]
