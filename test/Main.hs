module Main (main) where

import qualified Time
import qualified Plan

main :: IO ()
main = Time.tests >> Plan.tests
