package main

import (
	"context"
	"fmt"
	"math/rand"
	"sync"
	"time"
)

const (
	EXPERIMENT_DURATION = 10 * time.Second
	VALUE_MAX           = 1500
)

type WorkerResult struct {
	count    int
	duration time.Duration
}

type Client struct {
	*Cluster
	workers  int
	numKeys  int
	workload int
	debug    bool
}

func NewClient(confPath string, workers, numKeys, workload int, debug bool) *Client {
	return &Client{
		Cluster:  NewCluster(confPath),
		workers:  workers,
		numKeys:  numKeys,
		workload: workload,
		debug:    debug,
	}
}

func (c *Client) Run() {
	workloadName := map[int]string{50: "ycsb-a", 5: "ycsb-b", 0: "ycsb-c"}[c.workload]
	fmt.Printf("[Client] Peers: %v\n", c.peers)
	fmt.Printf("[Client] Workload: %s, Workers: %d, Keys: %d\n", workloadName, c.workers, c.numKeys)

	time.Sleep(2 * time.Second)
	c.runBenchmark()
}

func (c *Client) runBenchmark() {
	ctx, cancel := context.WithTimeout(context.Background(), EXPERIMENT_DURATION)
	defer cancel()

	resultCh := make(chan WorkerResult, c.workers)
	var wg sync.WaitGroup
	for i := 0; i < c.workers; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			resultCh <- c.worker(ctx)
		}()
	}
	wg.Wait()
	close(resultCh)

	var totalCount int
	var totalDuration time.Duration
	for res := range resultCh {
		totalCount += res.count
		totalDuration += res.duration
	}

	throughput := float64(totalCount) / EXPERIMENT_DURATION.Seconds()
	avgLatency := float64(0)
	if totalCount > 0 {
		avgLatency = float64(totalDuration.Milliseconds()) / float64(totalCount)
	}

	workloadName := map[int]string{50: "ycsb-a", 5: "ycsb-b", 0: "ycsb-c"}[c.workload]
	fmt.Printf("Benchmark completed\n")
	fmt.Printf("Total ops: %d\n", totalCount)
	fmt.Printf("Throughput: %.2f ops/sec\n", throughput)
	fmt.Printf("Avg latency: %.2f ms\n", avgLatency)
	fmt.Printf("RESULT:%s,%d,%d,%.2f,%.2f\n", workloadName, c.workers, c.numKeys, throughput, avgLatency)
}

func (c *Client) worker(ctx context.Context) WorkerResult {
	res := WorkerResult{}
	for {
		select {
		case <-ctx.Done():
			return res
		default:
		}

		key := fmt.Sprintf("k%d", rand.Intn(c.numKeys))
		start := time.Now()
		var ok bool

		if rand.Intn(100) < c.workload {
			value := randomValue(VALUE_MAX)
			_, ok = c.Execute([]byte(fmt.Sprintf("SET %s %s", key, value)))
		} else {
			_, ok = c.Execute([]byte(fmt.Sprintf("GET %s", key)))
		}

		if ok {
			res.count++
			res.duration += time.Since(start)
		}
	}
}

func randomValue(size int) string {
	const charset = "abcdefghijklmnopqrstuvwxyz0123456789"
	b := make([]byte, size)
	for i := range b {
		b[i] = charset[rand.Intn(len(charset))]
	}
	return string(b)
}
