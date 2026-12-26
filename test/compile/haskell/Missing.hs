module Missing where
data Action = Keep | Send | Revoke
data Plan = Hold | Submit | Stop
transition :: Action -> Plan
transition Keep = Hold
transition Send = Submit
