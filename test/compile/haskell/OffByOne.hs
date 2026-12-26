module OffByOne where
{-@ remaining :: cap:Int -> used:{v:Int | 0 <= v && v <= cap} -> {n:Int | n + used == cap && 0 <= n} @-}
remaining :: Int -> Int -> Int
remaining cap used = cap - used + 1
