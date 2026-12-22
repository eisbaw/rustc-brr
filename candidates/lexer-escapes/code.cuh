    case ScanMode:
        read(3,0);
        put(0xf9400860); // ldr x0,[x3,16]
        save(0,d);break;
    case NextScalar:
        read(5,0);
        put(0xa94004a0);
        literal(2,0);
        literal(4,0); // deterministic None payload
        advance();
        read(5,0);
        put(0xa90004a0);
        save(3,d);save(4,d,1);
        break;
    case Ascii:
        read(0,a);
        put(0x7102001f); // cmp w0,128
        put(0x1a9f27e0);
        save(0,d);break;
    case DecodeHex:
        read(0,a);
        put(0x5100c001); // sub w1,w0,48
        literal(2,32);
        put(0x2a020000); // orr w0,w0,w2
        put(0x51018400); // sub w0,w0,97
        put(0x7100181f); // cmp w0,6
        put(0x1a9f27e2); // cset w2,lo
        put(0x11002800); // add w0,w0,10
        put(0x7100283f); // cmp w1,10
        put(0x1a803020); // csel w0,w1,w0,lo
        put(0x1a9f27e1);
        put(0x2a010042); // orr w2,w2,w1
        save(2,d);save(0,d,1);break;
    case ScalarValue:
        read(0,a);
        literal(1,0x110000);
        put(0x6b01001f);
        put(0x1a9f27e2);
        literal(1,0xd800);
        put(0x4b010001); // sub w1,w0,w1
        put(0x7120003f); // cmp w1,2048
        put(0x1a9f37e1); // cset w1,hs
        put(0x0a010042); // and w2,w2,w1
        save(2,d);save(0,d,1);break;
    case SameOption:
        read(0,a);read(1,b);
        put(0xca010000);
        read(1,a,1);read(2,b,1);
        put(0xca020021);put(0xaa010000);
        put(0xf100001f);put(0x1a9f07e0);
        save(0,d);break;
    case Narrow:
        read(0,a);put(0x12001c00);save(0,d);break;
    case Mul:
    case Sum32:
        read(0,a);read(1,b);
        put(x.op==Mul?0x1b017c00:0x0b010000);
        save(0,d);break;
