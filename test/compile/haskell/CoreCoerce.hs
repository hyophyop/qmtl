module CoreCoerce where
import Qmtl.Observation
import Data.Coerce (coerce)

use :: Frozen -> Frozen -> Either Check Decision
use q r = withCut q $ \c -> withCut r $ \other ->
  local other 3 >>= \d -> decision c (coerce d) 8
