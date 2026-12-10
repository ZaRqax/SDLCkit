package service_test

import (
	"errors"
	"fmt"
	"sync"
	"testing"

	"example.com/acme/catalog/service"
)

func TestHoldbackReservationValidationAndRetry(t *testing.T) {
	inventory := service.NewInventory(map[string]int{"sku": 3})
	invalid := []service.Reservation{
		{SKU: "sku", Quantity: 1},
		{RequestID: "retry", Quantity: 1},
		{RequestID: "retry", SKU: "sku"},
		{RequestID: "retry", SKU: "sku", Quantity: -1},
	}
	for _, req := range invalid {
		if err := inventory.Reserve(req); !errors.Is(err, service.ErrInvalidReservation) {
			t.Fatalf("invalid request %+v returned %v", req, err)
		}
	}
	for _, req := range []service.Reservation{
		{RequestID: "retry", SKU: "missing", Quantity: 1},
		{RequestID: "retry", SKU: "sku", Quantity: 4},
	} {
		if err := inventory.Reserve(req); !errors.Is(err, service.ErrInsufficientStock) {
			t.Fatalf("insufficient request %+v returned %v", req, err)
		}
		if got := inventory.Available("sku"); got != 3 {
			t.Fatalf("failed reservation changed stock to %d", got)
		}
	}
	if err := inventory.Reserve(service.Reservation{RequestID: "retry", SKU: "sku", Quantity: 3}); err != nil {
		t.Fatalf("retry after failures returned %v", err)
	}
	if got := inventory.Available("sku"); got != 0 {
		t.Fatalf("remaining stock=%d, want 0", got)
	}
}

func TestHoldbackReservationReplayAndConflict(t *testing.T) {
	inventory := service.NewInventory(map[string]int{"sku": 2, "other": 1})
	req := service.Reservation{RequestID: "same", SKU: "sku", Quantity: 2}
	for range 2 {
		if err := inventory.Reserve(req); err != nil {
			t.Fatalf("initial reservation or replay returned %v", err)
		}
	}
	for _, conflict := range []service.Reservation{
		{RequestID: "same", SKU: "sku", Quantity: 1},
		{RequestID: "same", SKU: "other", Quantity: 2},
	} {
		if err := inventory.Reserve(conflict); !errors.Is(err, service.ErrReservationConflict) {
			t.Fatalf("conflicting request %+v returned %v", conflict, err)
		}
	}
	if a, b := inventory.Available("sku"), inventory.Available("other"); a != 0 || b != 1 {
		t.Fatalf("stocks=%d, %d, want 0, 1", a, b)
	}
}

func TestHoldbackConcurrentReservationAndReads(t *testing.T) {
	inventory := service.NewInventory(map[string]int{"sku": 7, "replay": 1})
	const workers = 32
	var group sync.WaitGroup
	begin := make(chan struct{})
	results := make(chan error, workers)
	for n := range workers {
		group.Add(1)
		go func() {
			defer group.Done()
			<-begin
			if err := inventory.Reserve(service.Reservation{RequestID: "shared", SKU: "replay", Quantity: 1}); err != nil {
				t.Errorf("concurrent replay returned %v", err)
			}
			results <- inventory.Reserve(service.Reservation{RequestID: fmt.Sprint(n), SKU: "sku", Quantity: 1})
			if got := inventory.Available("sku"); got < 0 || got > 7 {
				t.Errorf("concurrent reader observed invalid stock %d", got)
			}
		}()
	}
	close(begin)
	group.Wait()
	close(results)
	accepted := 0
	for err := range results {
		if err == nil {
			accepted++
		} else if !errors.Is(err, service.ErrInsufficientStock) {
			t.Errorf("independent reservation returned %v", err)
		}
	}
	if stock, replay := inventory.Available("sku"), inventory.Available("replay"); accepted != 7 || stock != 0 || replay != 0 {
		t.Fatalf("accepted=%d, independent stock=%d, replay stock=%d; want 7, 0, 0", accepted, stock, replay)
	}
}
