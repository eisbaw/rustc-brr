pub enum State {
    A,
    B,
}

pub fn consume(x: State) -> bool {
    let a = x;
    match a {
        State::A => true,
        State::B => false,
    }
}

pub fn exclusive(x: State, flag: bool) -> bool {
    if flag {
        consume(x)
    } else {
        !consume(x)
    }
}

pub fn inspect(x: State) -> bool {
    let first = match x {
        State::A => false,
        State::B => true,
    };
    match x {
        State::A => !first,
        State::B => consume(x),
    }
}
