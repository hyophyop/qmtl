{-# LANGUAGE LinearTypes #-}
module LinearDistinct where
data Permit = Permit Int
data Command = Command Permit
route :: Permit %1 -> Permit %1 -> (Command, Command)
route a b = (Command a, Command b)
