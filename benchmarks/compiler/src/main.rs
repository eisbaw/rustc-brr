fn main() {
    let input = std::env::args().nth(1).unwrap();
    let value = rustc_lexer::tokenize(&input)
        .filter(|token| token.kind == rustc_lexer::TokenKind::Ident)
        .map(|token| token.len as u64)
        .sum::<u64>();
    println!("{}", value + u64::from(bench_input::BIAS));
}
