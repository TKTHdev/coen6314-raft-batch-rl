# Video script: Learning to set Raft's batch size at runtime

Slides: video/raft_batch_rl_slides.pptx (the same text is in each slide's speaker notes). Target: 10:00 at about 140 words per minute.

## 1. Learning to set Raft’s batch size at runtime  (0:00–0:20, 47 words)

Hi, I’m Harunari Takata, and this is my COEN 6314 project: can a reinforcement-learning agent set the batch size of a Raft leader every second, better than a value tuned by hand? I’ll show the system, the approach, the results, including the failures, and what I learned.

## 2. Raft keeps one log on three servers  (0:20–1:11, 120 words)

First, some background. Raft is a consensus protocol: it keeps the same log of operations on several servers, here three, so the system keeps working if one of them fails. One server is the leader. When a client sends a write, the leader appends it to its log and flushes it to disk with an fsync. It then sends the new entry to the two followers, and each of them also flushes it and acknowledges. As soon as a majority, two of the three servers, has the entry on disk, the write is committed and the leader replies to the client. So every write pays for a disk flush and a network round trip. That cost is what batching shares.

## 3. The best batch size moves with the load  (1:11–1:48, 87 words)

Both the fsync and the replication round have a fixed cost per call, so the leader batches: it collects up to B requests, or waits 15 milliseconds, and writes them together. Under heavy load, a large B spreads that fixed cost over many writes and raises throughput. Under light load, a batch never fills, so every request waits for the timer. So the best B depends on the load, and the load changes while the system runs. Any fixed value is wrong for part of the time.

## 4. Can Q-learning beat a tuned B and AIMD?  (1:48–2:31, 100 words)

My question is whether tabular Q-learning can beat two policies an engineer would actually deploy. Baseline 1 is the best fixed batch size: of six values tried on training runs, 256 was best. Baseline 2 is AIMD, the feedback rule Clipper uses: halve B when the p99 latency exceeds the 50 millisecond target, double it when there is slack and requests are waiting. A second violates the target if its client-side p99 is above 50 milliseconds. Success, fixed in advance: fewer violating seconds than the best fixed B, and at least AIMD’s throughput at an equal or lower violation share.

## 5. No dataset, so I built the control loop into my Raft  (2:31–3:10, 90 words)

There is no dataset for this problem, so the data come from a real system. I extended TKT-Raft, my own Go implementation of Raft, with three things: an endpoint that changes B while the leader runs; per-second statistics such as the queue length, the replies and the leader’s p99; and a client that runs W closed-loop writers on a schedule and logs its own p99 every second. The cluster is three replicas and one client on a fast LAN. Every learning step costs one real second, so data are scarce.

## 6. Q-learning: one decision per second  (3:10–3:48, 89 words)

The controller is tabular Q-learning, as proposed. Every second it observes the queue length, the current B, and whether the leader’s p99 was under 25, between 25 and 50, or over 50 milliseconds: 330 states. It can halve, keep, or double B. The reward is normalized throughput minus a penalty that grows with how far the p99 is above 50 milliseconds. What the agent learns is a table: one value for each of the 990 state-action pairs, the reward it can expect from taking that action in that state.

## 7. How the agent was trained  (3:48–4:47, 138 words)

How was it trained? Every second, the agent observes the state and chooses an action: usually the best one in its table, but a random one with probability epsilon. One second later it receives the reward, and it updates that one cell with the Q-learning rule. I ran ten training runs on the cluster, sharing one table. Each run visited every load level from 1 to 1,024 clients in a random order, and epsilon fell from 1 to 0.1, so the agent explored less over time. Because Q-learning is off-policy, the six fixed-B baseline runs are also valid data: 2,237 transitions in total. I replayed all of them 200 times to get the final table. Then I froze it and ran the held-out test: load levels never seen in training, three repetitions per policy, nothing tuned on it.

## 8. Most throughput, but not fewer violations  (4:47–5:33, 107 words)

Here are the results on the held-out pattern, averaged over three repetitions. Q-learning had the highest throughput in every repetition: 2,208 writes per second on average. But it did not violate the target less often than the best fixed batch size: 45.2 percent of seconds against 39.3. So criterion (a) is not met. Criterion (b) is met: the same violation share as AIMD, with 50 percent more throughput. Its lead over the fixed value is inside that baseline’s spread across repetitions, so I don’t claim it as a win. Notice also that four of the five policies sit at exactly 45.2 percent. That number is a clue.

## 9. Two regimes: light load and overload  (5:33–6:17, 103 words)

Breaking the test down by load level explains the clue. On the left, violations: at 96 clients and above, every policy is over the target almost every second; below that, almost nobody is. That fixed block of seconds is the 45.2 percent. On the right, throughput. At light load, Q-learning keeps B at one or two and serves about three times more than B equals 256, because with few clients a batch of 256 never fills, and every request waits for the timer. Under overload the order flips: the fixed value serves the most, because the learned policy never raises B above eight.

## 10. One run, second by second: one success, two failures  (6:17–7:12, 127 words)

Here is one test run, second by second: the load on top, the batch size in the middle, and the client p99 at the bottom. Three examples. First, a success: at three clients the agent drops to B equals one, and the p99 falls from about 18 milliseconds to 5. Second, a failure of the agent: at 384 and 768 clients it alternates between four and eight every second instead of raising B. Third, a failure of AIMD: as soon as the latency exceeds the target, it halves B all the way down to one. Under closed-loop overload the latency is queueing, not waiting for a batch to fill. Halving B lowers throughput, which raises latency, which halves B again: positive feedback, exactly where control is needed.

## 11. The load, not B, decides violations  (7:12–7:56, 103 words)

Why can no policy reduce violations? This is the fixed-B training data by load level. Up to 32 clients, no batch size violates; from 128 up, every batch size does. In a closed loop, latency is at least the number of clients divided by the maximum throughput, and no B breaks that bound. An oracle that picked the best fixed B for each level would still violate in 38.3 percent of seconds, against 39.1 for the best single value: under one point of room. The room was in throughput at light load, up to ten times. I could have measured this before training.

## 12. A few noisy cells trap the agent  (7:56–8:45, 116 words)

So why didn’t the agent raise B under overload? The signal is there: after a doubling, the next second serves 229 more writes, against 70 after keeping and minus 127 after halving. The learned table is mostly sensible: at light load it halves, under overload it mostly doubles. But in the top row, the cell for B equals 4 says double, and the cell it leads to, B equals 8, says halve. Its values rest on six transitions per action. A table learns each cell independently, so a few noisy cells on the agent’s path are enough to trap it. The reward cap was not the cause: removing it changes less than one percent of decisions.

## 13. v2: sharing evidence removes the trap  (8:45–9:27, 96 words)

As a second iteration, decided after the test, I kept the same data and changed only the estimator: kernel-based fitted Q iteration, where each cell also uses its neighbours’ evidence. Since I had seen the test pattern, I evaluated it on a new one: a ramp up to 640 clients and back. In purple, v2 now raises B to 1,024 at the peak, matching the fixed value’s throughput, and steps back down at the end. Overall it had the highest throughput and reward. Violations did not move, 40.4 against 40.0 percent, because the load decides them.

## 14. Main insight and limitations  (9:27–10:03, 84 words)

To conclude: the learned controller beat AIMD clearly and had the most throughput, but did not reduce violations below the best fixed B. Three lessons. First, measure the headroom of your success metric before training; here it was under one point. Second, tabular RL failed through a few rarely visited cells, and sharing evidence between neighbours fixed that without new data. Third, latency-triggered AIMD is dangerous under closed-loop overload. Limitations: one cluster, writes only, closed-loop clients, three repetitions, and one post-hoc iteration. Thank you.

Total: 1407 words, about 10.1 minutes at 140 words per minute.
