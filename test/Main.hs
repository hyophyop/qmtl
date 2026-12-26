module Main (main) where

import qualified Forecast
import qualified Time
import qualified Plan
import qualified Execution
import qualified Placement
import qualified Allocation
import qualified Joint
import qualified Budget

main :: IO ()
main = Time.tests >> Plan.tests >> Execution.tests >> Placement.tests >> Allocation.tests >> Joint.tests >> Budget.tests >> Forecast.tests
