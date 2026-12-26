module CoreMixed where
import Qmtl.Observation

use :: Frozen -> Frozen -> Either Check Decision
use q r = withCut q $ \c -> withCut r $ \other ->
  local other 3 >>= \d -> decision c d 8
