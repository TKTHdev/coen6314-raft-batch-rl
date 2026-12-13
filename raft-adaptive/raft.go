package raft

import (
	"fmt"
	"net/rpc"
	"sync"
	"time"
)

const (
	LEADER = iota
	FOLLOWER
	CANDIDATE
)

type Config struct {
	ID             int
	ConfPath       string
	WriteBatchSize int // default: 128
	ReadBatchSize  int // default: 128
	Debug          bool
	AsyncLog       bool
	HTTPPort       int // 0 = no stats/control endpoint
}

type LogEntry struct {
	Command []byte
	Term    int
}

type ClientRequest struct {
	Command []byte
	RespCh  chan Response
	Arrive  time.Time // when the leader received the request
}

type Raft struct {
	currentTerm      int
	votedFor         int
	log              []LogEntry
	commitIndex      int
	lastApplied      int
	nextIndex        map[int]int
	matchIndex       map[int]int
	me               int
	state            int
	rpcConns         map[int]*rpc.Client
	heartBeatCh      chan bool
	clusterSize      int32
	sm               StateMachine
	ReqCh            chan ClientRequest
	ReadCh           chan []ClientRequest
	pendingResponses map[int]chan Response
	mu               sync.RWMutex
	peerIPPort       map[int]string
	storage          *Storage
	commitCond       *sync.Cond
	replicating      map[int]bool
	newLogEntryCh    chan bool
	writeBatchSize   int
	readBatchSize    int
	debug            bool
	leaderID         int
	pendingArrive    map[int]time.Time
	stats            *runtimeStats
}

func New(cfg Config, sm StateMachine) *Raft {
	writeBatchSize := cfg.WriteBatchSize
	if writeBatchSize == 0 {
		writeBatchSize = 128
	}
	readBatchSize := cfg.ReadBatchSize
	if readBatchSize == 0 {
		readBatchSize = 128
	}

	peerIPPort := ParseConfig(cfg.ConfPath)
	if _, ok := peerIPPort[cfg.ID]; !ok {
		panic(fmt.Sprintf("node id %d is not listed in %s", cfg.ID, cfg.ConfPath))
	}
	storage, err := NewStorage(cfg.ID, cfg.AsyncLog)
	if err != nil {
		panic(err)
	}
	term, votedFor, err := storage.LoadState()
	if err != nil {
		panic(err)
	}
	logs, err := storage.LoadLog()
	if err != nil {
		panic(err)
	}
	// Prepend dummy entry
	fullLog := []LogEntry{{Command: nil, Term: 0}}
	fullLog = append(fullLog, logs...)

	r := &Raft{
		currentTerm:      term,
		votedFor:         votedFor,
		log:              fullLog,
		commitIndex:      -1,
		lastApplied:      -1,
		nextIndex:        make(map[int]int),
		matchIndex:       make(map[int]int),
		me:               cfg.ID,
		state:            FOLLOWER,
		rpcConns:         make(map[int]*rpc.Client),
		heartBeatCh:      make(chan bool, 1),
		clusterSize:      int32(len(peerIPPort)),
		sm:               sm,
		ReqCh:            make(chan ClientRequest, 5000),
		ReadCh:           make(chan []ClientRequest, 500),
		pendingResponses: make(map[int]chan Response),
		mu:               sync.RWMutex{},
		peerIPPort:       peerIPPort,
		storage:          storage,
		replicating:      make(map[int]bool),
		newLogEntryCh:    make(chan bool, 1),
		writeBatchSize:   writeBatchSize,
		readBatchSize:    readBatchSize,
		debug:            cfg.Debug,
		leaderID:         -1,
		pendingArrive:    make(map[int]time.Time),
		stats:            newRuntimeStats(writeBatchSize),
	}
	r.commitCond = sync.NewCond(&r.mu)
	for peerID := range peerIPPort {
		r.nextIndex[peerID] = len(fullLog)
		r.matchIndex[peerID] = 0
	}

	listener, err := r.listenRPC(peerIPPort)
	if err != nil {
		panic(fmt.Sprintf("node %d cannot listen on %s: %v (is another node already using this id?)",
			cfg.ID, peerIPPort[cfg.ID], err))
	}

	go r.serveRPC(listener)
	go r.handleClientRequest()
	go r.runApplier()
	if cfg.HTTPPort > 0 {
		go r.serveStatsHTTP(cfg.HTTPPort)
	}
	return r
}

// Status is a read-only snapshot of a node's Raft state, for introspection by
// callers such as the pixel canvas display.
type Status struct {
	ID          int
	Term        int
	State       string
	LeaderID    int
	CommitIndex int
	LastApplied int
	LogLength   int
}

func (r *Raft) Status() Status {
	r.mu.RLock()
	defer r.mu.RUnlock()

	state := "UNKNOWN"
	switch r.state {
	case LEADER:
		state = "LEADER"
	case FOLLOWER:
		state = "FOLLOWER"
	case CANDIDATE:
		state = "CANDIDATE"
	}

	return Status{
		ID:          r.me,
		Term:        r.currentTerm,
		State:       state,
		LeaderID:    r.leaderID,
		CommitIndex: r.commitIndex,
		LastApplied: r.lastApplied,
		LogLength:   len(r.log),
	}
}

func (r *Raft) sendRead(server int) bool {
	r.mu.Lock()
	if r.rpcConns[server] == nil {
		r.mu.Unlock()
		r.dialRPCToPeer(server)
		return false
	}
	client := r.rpcConns[server]
	args := &ReadArgs{
		Term: r.currentTerm,
	}
	r.mu.Unlock()

	reply := &ReadReply{}
	if err := client.Call(Read, args, reply); err != nil {
		r.mu.Lock()
		logMsg := fmt.Sprintf("Error sending Read RPC to node %d: %v", server, err)
		r.logPutLocked(logMsg, PURPLE)
		r.rpcConns[server] = nil
		r.mu.Unlock()
		r.dialRPCToPeer(server)
		return false
	}

	return reply.Success
}

func (r *Raft) persistState() {
	if err := r.storage.SaveState(r.currentTerm, r.votedFor); err != nil {
		fmt.Printf("Error persisting state: %v\n", err)
	}
}
