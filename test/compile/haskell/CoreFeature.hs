module CoreFeature where

import Qmtl.Forecast.Training

-- A syntax tree, even one tagged as stored, cannot enter fitting directly.
bad :: Feature
bad = Stored (IntegerView BidRise)
