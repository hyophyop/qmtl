-- | These functions are used by the planner and the confirmed-fill ledger.
-- Quantities enter here as exact integers, independent of wire representation.
module Qmtl.Execution.Arithmetic (deficit, afterTrade) where

{-@ deficit :: target:Integer -> held:Integer -> leaves:Integer
            -> {n:Integer | 0 <= n &&
                 (target > held + leaves => (n > 0 && n + held + leaves == target)) &&
                 (target <= held + leaves => n == 0)} @-}
deficit :: Integer -> Integer -> Integer -> Integer
deficit target held leaves
  | target > held + leaves = target - held - leaves
  | otherwise = 0

{-@ afterTrade :: size:{n:Integer | 0 <= n}
               -> done:{n:Integer | 0 <= n && n <= size}
               -> delta:{n:Integer | 0 < n && n <= size - done}
               -> {left:Integer | 0 <= left && left + done + delta == size} @-}
afterTrade :: Integer -> Integer -> Integer -> Integer
afterTrade size done delta = size - done - delta
