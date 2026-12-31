{-# LANGUAGE OverloadedStrings #-}
module RiskWire (check) where

import Control.Monad (when)
import Data.Aeson
import Data.Aeson.Types (Parser)
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Control.Campaign as C
import qualified Qmtl.Control.Risk as R
import Qmtl.Execution.Authority (Effect(..))
import Qmtl.Strategy.Definition (validName)
import StrategyWire (strict,reason)

attempt :: [Value] -> Parser R.Attempt
attempt values = case values of
  [String "expose",n] -> R.Increase <$> positive n
  [String "reduce",String k,n] | validName k -> R.Reduce k <$> positive n
  [String "inquire"] -> pure R.Inquiry
  [String "reconcile"] -> pure R.Reconcile
  [String "record"] -> pure R.RecordBatch
  _ -> fail "invalid_input"
  where
    positive v = do
      n <- parseJSON v :: Parser Natural
      if n>0 then pure n else fail "invalid_size"

check :: C.Decision -> Object -> Parser Value
check decision input = do
  strict input ["run","book","at_ns","attempt","channel","prior","recovery"]
  book <- input .: "book"
  strict book ["owned","charged","orders"]
  charged <- book .: "charged"
  owned <- book .: "owned"
  orders <- book .: "orders"
  when (length orders>64) (fail "buffer_limit")
  position <- reason (R.exposure charged owned orders)
  action <- input .: "attempt" >>= attempt
  executor <- R.Executor <$> input .: "channel" <*> input .: "prior" <*> input .: "recovery"
  run <- input .: "run"
  start <- input .: "at_ns"
  finding <- reason (R.check decision run position start action executor)
  let label Pass="pass" :: Text
      label (Block why)=why
      label (Hold why)=why
  pure (object ["remaining" .= R.remaining finding,"deadline_ns" .= R.deadline finding,
                "world" .= label (R.admitted finding),"effect" .= label (R.final finding),
                "trade" .= False])
