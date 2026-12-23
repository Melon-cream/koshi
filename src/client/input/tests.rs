use super::*;

fn feed(parser: &mut InputParser, bytes: &[u8]) -> Vec<ClientInput> {
    let mut out = Vec::new();
    parser.feed(bytes, &mut out);
    out
}

fn only_key(out: Vec<ClientInput>) -> KeyCode {
    assert_eq!(out.len(), 1, "expected one event");
    match out.into_iter().next() {
        Some(ClientInput::Key(key)) => key,
        _ => panic!("expected a key"),
    }
}

#[test]
fn csi_and_ss3_arrows_become_keys() {
    let cases: &[(&[u8], KeyCode)] = &[
        (b"\x1b[A", KeyCode::Up),
        (b"\x1b[B", KeyCode::Down),
        (b"\x1b[C", KeyCode::Right),
        (b"\x1b[D", KeyCode::Left),
        (b"\x1bOA", KeyCode::Up),
        (b"\x1bOD", KeyCode::Left),
        (b"\x1b[H", KeyCode::Home),
        (b"\x1b[F", KeyCode::End),
        (b"\x1b[1~", KeyCode::Home),
        (b"\x1b[4~", KeyCode::End),
        (b"\x1b[5~", KeyCode::PageUp),
        (b"\x1b[6~", KeyCode::PageDown),
    ];
    for (bytes, expected) in cases {
        let mut parser = InputParser::new();
        assert_eq!(
            only_key(feed(&mut parser, bytes)),
            *expected,
            "bytes {bytes:?}"
        );
    }
}

#[test]
fn a_sequence_split_across_reads_is_still_one_key() {
    let mut parser = InputParser::new();
    assert!(feed(&mut parser, b"\x1b").is_empty());
    assert_eq!(only_key(feed(&mut parser, b"[B")), KeyCode::Down);

    let mut parser = InputParser::new();
    assert!(feed(&mut parser, b"\x1b[").is_empty());
    assert_eq!(only_key(feed(&mut parser, b"5~")), KeyCode::PageUp);

    let mut parser = InputParser::new();
    assert!(feed(&mut parser, b"\x1bO").is_empty());
    assert_eq!(only_key(feed(&mut parser, b"C")), KeyCode::Right);
}

#[test]
fn modified_and_unknown_sequences_stay_raw() {
    let mut parser = InputParser::new();
    assert!(matches!(
        feed(&mut parser, b"\x1b[1;5A").as_slice(),
        [ClientInput::Bytes(bytes)] if bytes == b"\x1b[1;5A"
    ));
    let mut parser = InputParser::new();
    assert!(matches!(
        feed(&mut parser, b"\x1bx").as_slice(),
        [ClientInput::Bytes(bytes)] if bytes == b"\x1bx"
    ));
}

#[test]
fn a_lone_esc_waits_for_the_idle_flush() {
    let mut parser = InputParser::new();
    assert!(feed(&mut parser, b"\x1b").is_empty());
    let mut out = Vec::new();
    parser.flush_idle(&mut out);
    assert!(matches!(out.as_slice(), [ClientInput::Bytes(bytes)] if bytes == b"\x1b"));

    let mut parser = InputParser::new();
    assert!(feed(&mut parser, b"\x1bO").is_empty());
    let mut out = Vec::new();
    parser.flush_idle(&mut out);
    assert!(matches!(out.as_slice(), [ClientInput::Bytes(bytes)] if bytes == b"\x1bO"));
}

#[test]
fn mouse_reports_are_still_parsed() {
    let mut parser = InputParser::new();
    let out = feed(&mut parser, b"\x1b[<0;5;3M");
    assert!(matches!(
        out.as_slice(),
        [ClientInput::Mouse(MouseInput {
            action: MouseAction::Press,
            button: MouseButton::Left,
            col: 4,
            row: 2,
            ..
        })]
    ));
}

fn only_paste(out: Vec<ClientInput>) -> Vec<u8> {
    assert_eq!(out.len(), 1, "expected one event");
    match out.into_iter().next() {
        Some(ClientInput::Paste(bytes)) => bytes,
        _ => panic!("expected a paste"),
    }
}

#[test]
fn a_bracketed_paste_is_one_event_without_the_markers() {
    let mut parser = InputParser::new();
    let out = feed(&mut parser, b"\x1b[200~if x:\r\t  y\x1b[A\x1b[201~");
    assert_eq!(only_paste(out), b"if x:\r\t  y\x1b[A");
}

#[test]
fn a_paste_split_across_reads_waits_for_the_end_marker() {
    let mut parser = InputParser::new();
    assert!(feed(&mut parser, b"\x1b[20").is_empty());
    assert!(feed(&mut parser, b"0~  one\r").is_empty());
    assert!(feed(&mut parser, b"  two\x1b[2").is_empty());
    assert_eq!(only_paste(feed(&mut parser, b"01~")), b"  one\r  two");
    assert!(matches!(feed(&mut parser, b"z").as_slice(), [ClientInput::Bytes(b)] if b == b"z"));
}

#[test]
fn text_before_a_paste_stays_typing() {
    let mut parser = InputParser::new();
    let out = feed(&mut parser, b"ab\x1b[200~cd\x1b[201~");
    assert!(matches!(
        out.as_slice(),
        [ClientInput::Bytes(typed), ClientInput::Paste(pasted)] if typed == b"ab" && pasted == b"cd"
    ));
}

#[test]
fn a_huge_paste_leaves_in_pieces_that_keep_every_byte() {
    let mut parser = InputParser::new();
    let body = vec![b'x'; MAX_PASTE * 2 + 10];
    let mut input = b"\x1b[200~".to_vec();
    input.extend_from_slice(&body);
    input.extend_from_slice(PASTE_END);
    let out = feed(&mut parser, &input);
    assert!(out.len() > 1);
    let mut joined = Vec::new();
    for event in out {
        match event {
            ClientInput::Paste(piece) => {
                assert!(piece.len() <= MAX_PASTE);
                joined.extend_from_slice(&piece);
            }
            _ => panic!("expected only paste pieces"),
        }
    }
    assert_eq!(joined, body);
}
