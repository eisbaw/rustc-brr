fn main() {
    let mut iter;
    {
        let text = String::from("a b");
        iter = rustc_lexer::tokenize(&text);
    }
    assert!(iter.next().is_some());
}
