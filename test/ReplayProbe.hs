{-# LANGUAGE OverloadedStrings #-}
module Main (main) where

import Qmtl.Stream
import Text.Read (readMaybe)

-- Apply unbucketed quotes through the public cursor used by the runtime.
main :: IO ()
main = do
  src <- either (fail . show) pure (source "demo" "X" 1 "demo-BTC")
  rows <- getContents >>= mapM (parse src) . lines
  (_, decisions, _) <- either (fail . show) pure (replay (begin src 32) rows)
  mapM_ (print . number) decisions
  where
    parse src line = case readMaybe line of
      Just (n,t,b,a) -> either (fail . show) pure (quote src n (t*1000) b a Nothing)
      Nothing -> fail "invalid replay input"
