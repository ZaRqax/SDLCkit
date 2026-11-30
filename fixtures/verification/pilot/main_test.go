package pilot_test

import (
	"testing"

	"example.com/verification/pilot"
)

func TestNewProductPreservesIDAndSKU(t *testing.T) {
	product := pilot.NewProduct("id")
	if product.ID != "id" || product.SKU != "bolt" {
		t.Fatalf("got %+v, want ID id and SKU bolt", product)
	}
}
