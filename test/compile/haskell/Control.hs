module Control where
data Plan = Hold | Submit
decide :: Bool -> Plan
decide ready = if ready then Submit else Hold
