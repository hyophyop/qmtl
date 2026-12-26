module Main (main) where

import Data.Aeson (encode)
import qualified Data.ByteString.Char8 as BS
import qualified Data.ByteString.Lazy.Char8 as BL
import System.IO (BufferMode (LineBuffering), hIsEOF, hSetBuffering, stdin, stdout)
import Control.Monad (unless)
import Protocol (respond)
import System.Environment (getArgs)
import qualified Probe
import qualified Probe.Budget as Budget

-- One input line, one result. A refusal does not poison the next request.
main :: IO ()
main = getArgs >>= dispatch
  where
    dispatch [] = serve
    dispatch ("--probe":rest) = Probe.main rest
    dispatch ("--budget":rest) = Budget.main rest
    dispatch _ = fail "unknown kernel mode"

serve :: IO ()
serve = do
  hSetBuffering stdout LineBuffering
  let loop = do
        ended <- hIsEOF stdin
        unless ended $ BS.getLine >>= BL.putStrLn . encode . respond >> loop
  loop
