module Main (main) where

import qualified Time
import qualified Plan
import qualified Execution
import qualified Placement
import qualified Allocation
import qualified Joint

main :: IO ()
main = Time.tests >> Plan.tests >> Execution.tests >> Placement.tests >> Allocation.tests >> Joint.tests
