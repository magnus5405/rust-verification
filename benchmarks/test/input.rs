fn over(a : u8) -> bool{
  a < 16
}

fn under(a : u8) -> bool{
  a > 16
}

fn over_and_over_b(a : u8) -> bool {under(a) && over(a) == false}