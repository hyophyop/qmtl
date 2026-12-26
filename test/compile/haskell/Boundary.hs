module Boundary where
import Data.Time.Clock.POSIX (getPOSIXTime)
import System.Environment (lookupEnv)
data Plan = Hold | Submit
decide :: Bool -> Plan
decide ready = if ready then Submit else Hold
readInputs :: IO Plan
readInputs = do
  now <- getPOSIXTime
  mode <- lookupEnv "QMTL_PROBE"
  pure (decide (even (floor now :: Integer) && mode == Just "1"))
