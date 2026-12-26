module Distinct where
data Permit = Permit Int
data Command = Command Permit
route :: Permit -> Permit -> (Command, Command)
route a b = (Command a, Command b)
