module Main where
data View = View Int Int
combine :: View -> View -> View -> [Int]
combine (View x _) (View y _) (View z _) = [x,y,z]
main :: IO ()
main = let q42 = View 42 5; q41 = View 41 5 in print (combine q42 q41 q42)
