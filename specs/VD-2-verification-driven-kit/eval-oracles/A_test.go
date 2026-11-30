package grpc_test

import (
	"context"
	"errors"
	"fmt"
	"testing"

	"example.com/acme/catalog/domain"
	"example.com/acme/catalog/repository"
	"example.com/acme/catalog/service"
	handler "example.com/acme/catalog/transport/grpc"
)

type holdbackContextKey struct{}

type holdbackProductRepo struct {
	get func(context.Context, string) (domain.Product, error)
}

var _ repository.ProductRepository = holdbackProductRepo{}
var _ repository.ProductRepository = (*repository.MemoryProductStore)(nil)

func (repo holdbackProductRepo) GetProduct(ctx context.Context, id string) (domain.Product, error) {
	return repo.get(ctx, id)
}

func TestHoldbackLookupThroughLayers(t *testing.T) {
	ctx := context.WithValue(context.Background(), holdbackContextKey{}, "original")
	const key = "lookup-key"
	expected := domain.Product{ID: "stored-id", SKU: "fixture-sku", Name: "Fixture", Price: 157}
	calls := 0
	repo := holdbackProductRepo{get: func(received context.Context, id string) (domain.Product, error) {
		calls++
		if received != ctx || id != key {
			t.Fatalf("lookup received context %v and ID %q", received, id)
		}
		return expected, nil
	}}
	got, err := handler.NewProductHandler(service.NewProductService(repo)).GetProduct(ctx, key)
	if calls != 1 || got != expected || err != nil {
		t.Fatalf("calls=%d, product=%+v, error=%v", calls, got, err)
	}
}

func TestHoldbackMemoryLookup(t *testing.T) {
	ctx := context.Background()
	row := repository.ProductRow{ID: "stored-id", SKU: "row-sku", Name: "Row name", Price: 419}
	store := repository.NewMemoryProductStore(map[string]repository.ProductRow{"key": row})
	legacy, err := store.FindProduct(ctx, "key")
	if legacy != row || err != nil {
		t.Fatalf("FindProduct returned %+v, %v", legacy, err)
	}
	h := handler.NewProductHandler(service.NewProductService(store))
	expected := domain.Product{ID: row.ID, SKU: row.SKU, Name: row.Name, Price: row.Price}
	got, err := h.GetProduct(ctx, "key")
	if got != expected || err != nil {
		t.Fatalf("GetProduct returned %+v, %v", got, err)
	}
	got, err = h.GetProduct(ctx, "missing")
	if got != (domain.Product{}) || !errors.Is(err, repository.ErrProductNotFound) {
		t.Fatalf("missing lookup returned %+v, %v", got, err)
	}
	canceled, cancel := context.WithCancel(ctx)
	cancel()
	got, err = h.GetProduct(canceled, "key")
	if got != (domain.Product{}) || !errors.Is(err, context.Canceled) {
		t.Fatalf("canceled lookup returned %+v, %v", got, err)
	}
}

func TestHoldbackLookupErrorIdentity(t *testing.T) {
	cause := errors.New("storage unavailable")
	repo := holdbackProductRepo{get: func(context.Context, string) (domain.Product, error) {
		return domain.Product{ID: "incomplete"}, fmt.Errorf("storage: %w", cause)
	}}
	svc := service.NewProductService(repo)
	h := handler.NewProductHandler(svc)
	for _, lookup := range []func(context.Context, string) (domain.Product, error){svc.GetProduct, h.GetProduct} {
		got, err := lookup(context.Background(), "key")
		if got != (domain.Product{}) || !errors.Is(err, cause) {
			t.Fatalf("failed lookup returned %+v, %v", got, err)
		}
	}
}
