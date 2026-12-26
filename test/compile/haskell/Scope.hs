{-# LANGUAGE RankNTypes, RoleAnnotations #-}
module Scope (View, withCut, combine) where

type role View nominal
data View c = View Int Int
withCut :: Int -> Int -> (forall c. View c -> r) -> r
withCut cut ticks f = f (View cut ticks)
combine :: View c -> View c -> View c -> [Int]
combine (View x _) (View y _) (View z _) = [x,y,z]
