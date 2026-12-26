{-# LANGUAGE OverloadedStrings #-}
module Support (fixture, field, must, expect, checkSeries) where

import Data.Aeson
import Data.Aeson.Types (parseEither)
import Control.Monad (unless)

must :: Show e => Either e a -> IO a
must = either (fail . show) pure

field :: FromJSON a => Object -> Key -> IO a
field o k = must (parseEither (.: k) o)

fixture :: String -> IO (Object, Object)
fixture name = do
  obj <- eitherDecodeFileStrict' ("contracts/fixtures/" ++ name ++ ".json") >>= must
  (,) <$> field obj "input" <*> field obj "expected"

expect :: (Show a, Eq a) => String -> a -> a -> IO ()
expect label want got = unless (want == got) $
  fail (label ++ ": expected " ++ show want ++ ", observed " ++ show got)

checkSeries :: (Show a, Eq a) => String -> [a] -> [a] -> IO ()
checkSeries rule = go 1 Nothing
  where
    go _ _ [] [] = pure ()
    go n prev (a:as) (b:bs)
      | a == b = go (n+1) (Just b) as bs
      | otherwise = expect (label n prev) a b
    go n prev as bs = expect (label n prev) as bs
    label n prev = rule ++ " at " ++ show (n :: Int) ++ ", previous " ++ show prev
