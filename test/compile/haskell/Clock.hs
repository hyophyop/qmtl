module Clock where
import Data.Time.Clock.POSIX (getPOSIXTime)
data Plan = Hold | Submit
decide :: Bool -> Plan
decide ready = do
  now <- getPOSIXTime
  pure (if ready && even (floor now :: Integer) then Submit else Hold)
