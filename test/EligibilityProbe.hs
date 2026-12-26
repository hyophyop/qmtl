module Main (main) where

import Qmtl.Bar.Eligibility (eligible)
import Text.Read (readMaybe)

-- The probe accepts tuples generated in check_d3.py, no expected outputs.
main :: IO ()
main = getContents >>= mapM_ check . lines
  where
    check line = case readMaybe line of
      Just (n,r,e,a,t,s,p,f) -> print (eligible n r e a t s p f)
      Nothing -> fail "invalid probe input"
