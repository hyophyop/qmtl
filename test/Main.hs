module Main (main) where

import qualified Time
import qualified Plan
import qualified Execution

main :: IO ()
main = Time.tests >> Plan.tests >> Execution.tests
