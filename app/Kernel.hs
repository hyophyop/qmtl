module Main (main) where

import Data.Aeson (Value, encode)
import qualified Data.ByteString.Char8 as BS
import qualified Data.ByteString.Lazy.Char8 as BL
import System.IO (BufferMode (LineBuffering), hIsEOF, hSetBuffering, stdin, stdout)
import Control.Monad (unless)
import Protocol (respond, respondWith)
import DispatchWire (continueJournal)
import System.Environment (getArgs)
import qualified Probe
import qualified Probe.Budget as Budget

-- One input line, one result. A refusal does not poison the next request.
main :: IO ()
main = getArgs >>= dispatch
  where
    dispatch [] = serve () (\() line -> ((), respond line))
    dispatch ["--journal"] = serve Nothing (respondWith . continueJournal)
    dispatch ("--probe":rest) = Probe.main rest
    dispatch ("--budget":rest) = Budget.main rest
    dispatch _ = fail "unknown kernel mode"

serve :: state -> (state -> BS.ByteString -> (state, Value)) -> IO ()
serve initial answer = do
  hSetBuffering stdout LineBuffering
  let loop state = do
        ended <- hIsEOF stdin
        unless ended $ do
          line <- BS.getLine
          let (next, response) = answer state line
          BL.putStrLn (encode response)
          next `seq` loop next
  loop initial
