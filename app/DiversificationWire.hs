{-# LANGUAGE OverloadedStrings #-}
module DiversificationWire (readSample, report) where

import Control.Monad (unless)
import Data.Aeson
import Data.Aeson.Types (Parser,Pair)
import qualified Qmtl.Portfolio.Diversification as D
import qualified Qmtl.Portfolio.Limit as L
import StrategyWire (strict,reason)

readSample :: [Key] -> L.Binding -> Object -> Parser D.Sample
readSample extras boundary o = do
  strict o (extras ++ ["schema","owners","cut","source_revision","policy",
    "estimator","objective","window","ttl","previous","caps","groups","turnover","risk_bps","series"])
  estimator <- o .: "estimator"
  objective <- o .: "objective"
  unless (estimator==String "sample@1" && objective==String "mdp@1") (fail "unsupported_schema")
  initial <- o .: "previous"
  limits <- D.Constraints <$> o .: "caps" <*> o .: "groups" <*> o .: "turnover" <*> o .: "risk_bps"
  evidence <- D.Evidence <$> o .: "window" <*> o .: "ttl" <*> pure limits
                         <*> (o .: "series" >>= mapM history)
  reason (D.sample boundary initial evidence)
  where
    history row = do
      strict row ["owner","source","currency","capital","periods"]
      let period (a,b,c,d,e) = D.Period a b c d e
      D.History <$> row .: "owner" <*> row .: "source" <*> row .: "currency"
                <*> row .: "capital" <*> (map period <$> row .: "periods")

metrics :: [Rational] -> D.Metrics -> Value
metrics w m = object
  ["weights_e12" .= map D.scaled w, "dr_e12" .= D.scaled (D.ratio m)
  ,"variance_e12" .= D.scaled (D.variance m), "risk_e12" .= D.scaled (D.risk m)
  ,"concentration_e12" .= D.scaled (D.concentration m)]

report :: D.Sample -> D.Outcome -> [Pair]
report input outcome =
  let binding = D.boundary input
      policy = D.constraints (D.evidence input)
      prior = D.previous input
      (world,account,market) = L.destination binding
      fixed =
        ["trade" .= False, "world" .= world, "account" .= account, "market" .= market
        ,"source" .= L.source binding, "policy" .= L.policy binding, "cut" .= L.asOf binding
        ,"window" .= D.window (D.evidence input), "owners" .= L.members binding
        ,"estimator" .= String "sample@1", "objective" .= String "mdp@1"
        ,"previous" .= prior, "caps" .= D.caps policy, "groups" .= D.groups policy
        ,"turnover_limit" .= D.allowedTurnover policy, "risk_bps" .= D.riskBps policy]
  in fixed ++ case outcome of
    D.Hold why ->
      ["status" .= String "held","reason" .= why,"fallback" .= String "preserve"
      ,"limits" .= prior,"turnover" .= (0::Int),"continuous" .= Null,"assigned" .= Null]
    D.Proposed target ->
      ["status" .= String "optimal","reason" .= Null,"fallback" .= Null
      ,"limits" .= D.limits target,"turnover" .= D.turnover target
      ,"continuous" .= metrics (D.continuous target) (D.optimum target)
      ,"assigned" .= metrics (D.weights target) (D.installedEstimate target)]
