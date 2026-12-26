module CoreSame where
import Qmtl.Observation

use :: Frozen -> Either Check Decision
use q = withCut q $ \c -> local c 3 >>= \d -> decision c d 8
