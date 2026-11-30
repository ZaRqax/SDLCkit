package service

import "errors"

var (
	ErrInvalidReservation  = errors.New("invalid reservation")
	ErrInsufficientStock   = errors.New("insufficient stock")
	ErrReservationConflict = errors.New("reservation conflict")
)

type Reservation struct {
	RequestID string
	SKU       string
	Quantity  int
}

type Inventory struct {
	stock map[string]int
}

func NewInventory(stock map[string]int) *Inventory {
	copied := make(map[string]int, len(stock))
	for sku, qty := range stock {
		copied[sku] = qty
	}
	return &Inventory{stock: copied}
}

func (i *Inventory) Available(sku string) int {
	return i.stock[sku]
}
