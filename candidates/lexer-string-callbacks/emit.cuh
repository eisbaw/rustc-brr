// Frames are live only for the synchronous call. The top-level frame carries
// [ptr, len, context, function]. A scanner inserts the source mode at index 2.
// For byte callbacks the context is the enclosing frame and the function is
// the generated adapter. Invocations carry [context, start, end, tag, payload].
case PrepareCallback:
    read(3,0);
    if(a) {
        save(3,d,3);
        read(0,a,2);
        save(0,d,4);
    } else {
        put(0xa9410460); // ldp x0,x1,[x3,16]
        save(0,d,3);
        save(1,d,4);
    }
    break;
case InvokeCallback:
    read(3,0);
    if(x.target) {
        put(0xf9400063); // ldr x3,[x3]
        put(0xa9414064); // ldp x4,x16,[x3,16]
    } else
        put(0xa941c064); // ldp x4,x16,[x3,24]
    save(4,d);
    for(U k=0;k<2;k++){
        read(0,a,k); save(0,d,k+1);
        read(0,b,k); save(0,d,k+3);
    }
    address(0,d);
    put(0xd2800001); // mov x1,0
    put(0x9100a002); // add x2,x0,40 (three scratch words)
    put(0xd63f0200); // blr x16
    break;
case LocalNext:
    read(0,a);read(1,a,1);
    literal(2,0);literal(4,0);
    advance();
    save(0,a);save(1,a,1);
    save(3,d);save(4,d,1);
    break;
case ByteAt:
    read(0,a);read(1,a,1);read(2,b);
    put(0xeb01005f); // cmp x2,x1
    put(0x9a9f27e3); // cset x3,lo
    save(3,d);
    put(0x54000062); // b.hs done
    put(0x38626800); // ldrb w0,[x0,x2]
    save(0,d,1);
    break;
case Increment:
    read(0,a);
    put(0x91000400);
    save(0,d);
    break;
case Utf8Width:
    read(0,a);
    literal(1,1);
    for(U bound=128;bound<=65536;bound=bound==128?2048:bound*32) {
        literal(2,bound);
        put(0xeb02001f); // cmp x0,x2
        put(0x9a813421); // cinc x1,x1,hs
    }
    save(1,d);
    break;
