{-# LANGUAGE LinearTypes #-}
module LinearDuplicate where
data Permit = Permit Int
data Command = Command Permit
route :: Permit %1 -> Permit %1 -> (Command, Command)
route a _ = (Command a, Command a)
