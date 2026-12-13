package main

import (
	"fmt"
	"math/rand"
	"os"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// phase is one step of a load schedule: `workers` closed-loop workers for `dur`.
type phase struct {
	dur     time.Duration
	workers int
}

// parseSchedule reads "20:1,20:64,20:1024" (seconds:workers, comma separated).
func parseSchedule(s string) ([]phase, error) {
	var out []phase
	for _, f := range strings.Split(s, ",") {
		p := strings.Split(strings.TrimSpace(f), ":")
		if len(p) != 2 {
			return nil, fmt.Errorf("bad phase %q", f)
		}
		d, err1 := strconv.ParseFloat(p[0], 64)
		w, err2 := strconv.Atoi(p[1])
		if err1 != nil || err2 != nil || d <= 0 || w < 0 {
			return nil, fmt.Errorf("bad phase %q", f)
		}
		out = append(out, phase{time.Duration(d * float64(time.Second)), w})
	}
	return out, nil
}

type completion struct {
	done time.Time
	lat  time.Duration
	ok   bool
}

// Bench runs a write-only closed-loop load whose number of active workers follows
// a schedule, and writes one CSV row per wall-clock second with the throughput
// and latency percentiles of the requests that completed in that second.
type Bench struct {
	*Cluster
	schedule []phase
	numKeys  int
	out      string
}

func (b *Bench) Run() error {
	maxW := 0
	var total time.Duration
	for _, p := range b.schedule {
		if p.workers > maxW {
			maxW = p.workers
		}
		total += p.dur
	}
	f, err := os.Create(b.out)
	if err != nil {
		return err
	}
	defer f.Close()
	fmt.Fprintln(f, "unix_s,active,completed,failed,mean_ms,p50_ms,p90_ms,p99_ms,max_ms")

	var active atomic.Int64
	var stop atomic.Bool
	compCh := make(chan completion, 1<<16)
	var wg sync.WaitGroup
	for i := 0; i < maxW; i++ {
		wg.Add(1)
		go func(id int64) {
			defer wg.Done()
			rng := rand.New(rand.NewSource(id + time.Now().UnixNano()))
			val := randomValue(VALUE_MAX)
			for !stop.Load() {
				if id >= active.Load() {
					time.Sleep(5 * time.Millisecond)
					continue
				}
				key := fmt.Sprintf("k%d", rng.Intn(b.numKeys))
				start := time.Now()
				_, ok := b.Execute([]byte(fmt.Sprintf("SET %s %s", key, val)))
				compCh <- completion{time.Now(), time.Since(start), ok}
			}
		}(int64(i))
	}

	// Collector: bucket completions by wall-clock second. Every second from the
	// start of the run gets a row, including seconds with no completion (a stall),
	// so that such seconds are not lost from the data.
	collected := make(chan struct{})
	runStart := time.Now().Unix()
	go func() {
		defer close(collected)
		buckets := map[int64][]float64{}
		failed := map[int64]int{}
		activeAt := map[int64]int64{}
		next := runStart // first second not yet written
		flush := func(upTo int64) {
			for ; next < upTo; next++ {
				l := buckets[next]
				sort.Float64s(l)
				mean, mx := 0.0, 0.0
				for _, v := range l {
					mean += v
				}
				if len(l) > 0 {
					mean /= float64(len(l))
					mx = l[len(l)-1]
				}
				fmt.Fprintf(f, "%d,%d,%d,%d,%.2f,%.2f,%.2f,%.2f,%.2f\n", next, activeAt[next], len(l), failed[next],
					mean, pq(l, .5), pq(l, .9), pq(l, .99), mx)
				delete(buckets, next)
				delete(failed, next)
				delete(activeAt, next)
			}
		}
		tick := time.NewTicker(100 * time.Millisecond)
		defer tick.Stop()
		for {
			select {
			case c, ok := <-compCh:
				if !ok {
					last := next
					for k := range buckets {
						if k >= last {
							last = k + 1
						}
					}
					flush(last)
					return
				}
				s := c.done.Unix()
				if c.ok {
					buckets[s] = append(buckets[s], float64(c.lat.Microseconds())/1000.0)
				} else {
					failed[s]++
				}
			case now := <-tick.C:
				activeAt[now.Unix()] = active.Load()
				flush(now.Unix() - 1)
			}
		}
	}()

	fmt.Printf("[Bench] peers %v, schedule %v (%.0fs), max workers %d\n", b.peers, b.schedule, total.Seconds(), maxW)
	for _, p := range b.schedule {
		active.Store(int64(p.workers))
		fmt.Printf("[Bench] %s workers=%d for %v\n", time.Now().Format("15:04:05"), p.workers, p.dur)
		time.Sleep(p.dur)
	}
	active.Store(0)
	stop.Store(true)
	// Let in-flight requests finish (bounded), then close the stream.
	done := make(chan struct{})
	go func() { wg.Wait(); close(done) }()
	select {
	case <-done:
	case <-time.After(60 * time.Second):
		fmt.Println("[Bench] warning: some requests still in flight after 60 s")
	}
	close(compCh)
	<-collected
	fmt.Println("[Bench] done")
	return nil
}

func pq(sorted []float64, q float64) float64 {
	if len(sorted) == 0 {
		return 0
	}
	return sorted[int(q*float64(len(sorted)-1)+0.5)]
}
