module Main (main) where

import qualified Time
import qualified Plan
import qualified Execution
import qualified Placement
import qualified Allocation

main :: IO ()
main = Time.tests >> Plan.tests >> Execution.tests >> Placement.tests >> Allocation.tests
