module Env where
import System.Environment (lookupEnv)
data Plan = Hold | Submit
decide :: Bool -> Plan
decide ready = do
  mode <- lookupEnv "QMTL_PROBE"
  pure (if ready && mode == Just "1" then Submit else Hold)
