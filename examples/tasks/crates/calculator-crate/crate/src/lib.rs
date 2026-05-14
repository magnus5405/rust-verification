pub mod formula;

pub mod geometry {
    pub fn area_of_square(side: i8) -> i8 {
        side * side
    }

    pub fn area_of_rectangle(length: i8, width: i8) -> i8 {
        length * width
    }

    pub fn area_of_triangle(base: i8, height: i8) -> i8 {
        let rectangle_area = base * height;
        rectangle_area / 2
    }
}

pub mod ops;
