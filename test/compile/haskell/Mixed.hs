module Mixed where
import Scope
use :: Int -> Int -> [Int]
use n m = withCut n 5 $ \q42 -> withCut m 5 $ \q41 -> combine q42 q41 q42
