# StrideSeal wire format, version 1

## Link contract

Use one ordered, point-to-point byte stream per direction with a fixed count N from 1 to 16. A sample is a vector of N signed 16-bit integers. Both endpoints agree on N and the semantics of each channel before use. The sequence advances once for every vector passed to the encoder, even if the packet is later lost. Sequence distance is measured in samples, with no claim about elapsed time.

Use one encoder and one decoder for the lifetime of a stream. Reset the decoder on disconnect or transmitter restart. A gap of 65,536 or more updates is ambiguous and requires a reset. Packet reordering, replay and mixing independent senders are outside the contract.

## Framing

The sender applies short-frame COBS to each raw packet, then appends one zero delimiter. Each nonzero run becomes a byte equal to the run length plus one, followed by the run. Empty runs count, including a trailing run after a zero. An empty delimiter can be ignored. Discard an overlong frame up to the next delimiter. The maximum wire length is `7 + 2N` bytes, including that delimiter.

All multibyte fields are little endian. Offsets are for the raw packet before COBS.

| Offset | Size | Meaning |
| --- | --- | --- |
| 0 | 1 | Control. Low five bits are the mode. Bits 5, 6 and 7 authorize exact repair at distances 2, 3 and 4. |
| 1 | 2 | Sequence modulo 65,536, initially zero |
| 3 | M | Wide-channel mask in modes 18–31 only. M is ceil(N / 8) or zero when absent. |
| 3 + M | P | Packed readings in channel order, least significant bits first |
| 3 + M + P | 2 | CRC over the logical packet described below |

| Mode | Meaning |
| --- | --- |
| 0–15 | Every channel uses that many low bits of its current value. Zero bits repeats the reference. |
| 16 | Absolute. Every channel carries all 16 bits. |
| 17 | Start. Absolute readings, sequence 0–3 only, repair flags clear. Each starts a fresh reference. |
| 18–31 | Base width is mode minus 18. A set bit j in the mask makes channel j a full 16-bit word. |

A mask must contain at least one but fewer than N set bits and no bits outside the N channels. Concatenate channel fields without alignment. P is the ceiling of total field bits divided by 8. Unused high bits in the last byte must be zero. Reject any mismatch between the implied and received length.

## Reference selection

Define `S(x) = ((x + 32768) mod 65536) - 32768`, with nonnegative modulo. For the first four vectors, send mode 17. Afterwards send mode 16 whenever the sequence modulo 32 equals zero, including wraparound. Keep the last four source vectors across periodic absolute frames.

For each channel with current value x and each of the prior four values r, compute `e = S(x - r)`. Choose the smallest width b that works for all four errors. Width zero is allowed only if all errors are zero. For b from 1 to 16, each error must be in the interval from `-2^(b-1)` through `2^(b-1)-1`, inclusive.

Compare the following sizes in bytes and take the shortest. Resolve equal costs in the order listed.

1. Absolute data, 2N bytes.
2. Common width, ceil(N times the largest required width divided by 8).
3. For each base width from 0 to 13 that occurs as a required width, add a mask and full words for channels that need more than the base. Round the total data bits up to bytes before adding the mask. Try narrower bases first.

For a compressed channel transmit the low b bits of **x**. For b from 1 to 15 the decoder uses its latest accepted reading r, `m = 2^b` and received bits L.

```text
delta = ((L - r + m/2) mod m) - m/2
x = S(r + delta)
```

The allowed interval contains exactly one representative of every residue modulo m. The sender checked all four possible reference values, so the decoder gets the original current value after zero to three consecutive losses if it had a valid reference. Width 16 always decodes as an absolute signed word.

## Exact gap checks

For each distance d in {2, 3, 4}, test every intervening position i from 1 to d − 1. With endpoint readings a from sequence t − d and b from t, the proposed value for each channel is

```text
predicted = S(a + floor((i * S(b - a) + floor(d/2)) / d))
```

This rule follows the shorter signed path around the 16-bit ring and rounds half steps toward the higher unwrapped integer. A half-turn chooses −32768. The sender sets bit d + 3 only if **all** intervening values in **all** channels equal the proposed integers. Each gap is checked independently. The C++ sender uses an integer inequality that avoids division.

If the sequence distance from the receiver's last accepted sample is d and that specific flag is set, emit the intervening vectors in order as recovered history, then the current live vector. With a clear flag, emit only the current vector. No repair is permitted on a start packet. The flags are statements by a trusted sender, not cryptographic evidence.

## Integrity and resynchronization

Use CRC-16/IBM-3740, also called CCITT-FALSE. Polynomial 0x1021, initial value 0xFFFF, no reflection, final XOR 0. The check value for the ASCII digits 123456789 is 0x29B1. Feed these bytes in order.

1. The version tag 0x51 and N as one byte each. Both are implicit.
2. Control, two sequence bytes and any mask bytes.
3. N **reconstructed** 16-bit little-endian readings, including any bits inferred from the reference.

The CRC binds the reconstructed result to the packet. A 16-bit CRC can miss some errors and provides no authentication. Check size, padding and CRC before emitting anything or changing the reference.

- Accept a valid start even after an earlier session. It clears the reference and installs its full vector.
- Ignore an ordinary duplicate of the last accepted sequence. A compressed packet needs a previous sample and a modular distance from 1 to 4. Otherwise wait for an absolute or start frame.
- A valid absolute frame can restore synchronization following any shorter-than-wrap outage. With no additional losses a scheduled absolute frame arrives within the next 32 updates. A later frame can also be absolute if compression did not help.
- On invalid input leave the reference untouched. A lost delimiter can cause the adjacent frames to be discarded together. Discard data through the next delimiter before parsing a new frame.

## Interoperability vectors

For N = 6 encode vectors `(t, 0, 0, 0, 0, 0)` from t = 0 through 8 without resetting. The following hexadecimal strings include COBS and the delimiter.

| Sequence | Wire bytes in hex |
| --- | --- |
| 0 | `02110101010101010101010101010103c69100` |
| 4 | `03e404020401037cf900` |
| 8 | `03e40802080103cef900` |

If 4 is accepted and the next packet is 8, the callback receives 5, 6 and 7 marked recovered, then 8 marked live. In packet 8 the control byte 0xE4 carries common width 4 and all three gap flags.
