module Coerce where
import Data.Coerce (coerce)
import Scope
use :: Int -> Int -> [Int]
use n m = withCut n 5 $ \q42 -> withCut m 5 $ \q41 -> combine q42 (coerce q41) q42
