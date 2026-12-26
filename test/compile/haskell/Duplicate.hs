module Duplicate where
data Permit = Permit Int
data Command = Command Permit
route :: Permit -> Permit -> (Command, Command)
route a _ = (Command a, Command a)
