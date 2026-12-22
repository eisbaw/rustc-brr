// The capture is a pair of words. The caller retains the function address
// in the third word for every subsequent invocation of the same FnMut.
case ReadCapture:
read(3, 0);
put(0xa9400460); // ldp x0,x1,[x3]
save(0, d);
save(1, d, 1);
break;
case WriteCapture:
read(3, 0);
read(0, a);
read(1, a, 1);
put(0xa9000460);
break;
case Absent:
for (U k = 0; k < 8; k++)
    save(31, d, k);
break;
case EmptySlice:
read(0, a, 1);
put(0xf100001f);
put(0x1a9f17e0);
save(0, d);
break;
case LastField:
// The constructor returns the word count of the compact active
// record in x0. A zero count is reserved for None.
address(10, a);
read(1, a, 7);
put(0xd1000421);
put(0xf8617940); // ldr x0,[x10,x1,lsl 3]
save(0, d);
break;
case SliceFrom:
read(0, a);
read(1, a, 1);
read(2, b);
put(0xeb02003f); // cmp x1,x2
put(0x54000042); // b.hs in_bounds
put(0xd4200000);
put(0x8b020000);
put(0xcb020021);
put(0xb40000c1); // cbz x1,done
put(0x39400003); // ldrb w3,[x0]
put(0x53067c63); // lsr w3,w3,6
put(0x7100087f);
put(0x54000041); // b.ne done
put(0xd4200000); // disallow UTF-8 continuation bytes
save(0, d);
save(1, d, 1);
break;
