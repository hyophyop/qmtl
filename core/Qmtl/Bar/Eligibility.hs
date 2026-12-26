-- This module is compiled into the runtime. The plugin checks the very same
-- functions in isolation. Keep millisecond arithmetic unbounded.
module Qmtl.Bar.Eligibility (eligible, latest) where

{-@ eligible :: now:Integer -> required:Integer -> exact:Bool -> age:Integer
             -> end:Integer -> received:Integer -> applied:Bool -> confirmed:Bool
             -> {v:Bool | v <=> (end <= required && required <= now &&
                  received <= now && applied && confirmed &&
                  (if exact then end == required else now - end <= age))} @-}
eligible :: Integer -> Integer -> Bool -> Integer -> Integer -> Integer -> Bool -> Bool -> Bool
eligible now required exact age end received applied confirmed =
  end <= required && required <= now && received <= now && applied && confirmed
    && (if exact then end == required else now - end <= age)

{-@ latest :: a:Integer -> b:Integer -> {v:Integer | (v == a || v == b) && v >= a && v >= b} @-}
latest :: Integer -> Integer -> Integer
latest a b = if a > b then a else b
