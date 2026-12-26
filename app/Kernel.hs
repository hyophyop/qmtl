module Main (main) where

import Data.Aeson (encode)
import qualified Data.ByteString.Char8 as BS
import qualified Data.ByteString.Lazy.Char8 as BL
import System.IO (BufferMode (LineBuffering), hIsEOF, hSetBuffering, stdin, stdout)
import Control.Monad (unless)
import Protocol (respond)

-- One input line, one result. A refusal does not poison the next request.
main :: IO ()
main = do
  hSetBuffering stdout LineBuffering
  let loop = do
        ended <- hIsEOF stdin
        unless ended $ BS.getLine >>= BL.putStrLn . encode . respond >> loop
  loop
