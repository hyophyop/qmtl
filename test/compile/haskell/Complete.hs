module Complete where
data Action = Keep | Send | Revoke
data Plan = Hold | Submit | Stop
transition :: Action -> Plan
transition Keep = Hold
transition Send = Submit
transition Revoke = Stop
