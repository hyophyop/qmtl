-- | The actual posting primitive used during attribution. The caller checks
-- both the unallocated amount in this notice and the owner's remaining cap.
module Qmtl.Portfolio.Quantity (post) where

{-@ post :: cap:{v:Integer | 0 <= v}
         -> old:{v:Integer | 0 <= v && v <= cap}
         -> free:{v:Integer | 0 <= v}
         -> delta:{v:Integer | 0 <= v && v <= free && old + v <= cap}
         -> (new::{v:Integer | old <= v && v <= cap && v == old + delta},
                   {v:Integer | 0 <= v && v + new == free + old}) @-}
post :: Integer -> Integer -> Integer -> Integer -> (Integer,Integer)
post _ old free delta = (old + delta, free - delta)
