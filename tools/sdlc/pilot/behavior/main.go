package main

import (
	"encoding/json"
	"log"
	"os"

	"example.com/verification/pilot"
	"example.com/verification/pilot/gen"
)

func main() {
	result := make([][3]string, 0, len(os.Args)-1)
	for _, id := range os.Args[1:] {
		product := pilot.NewProduct(id)
		result = append(result, [3]string{product.ID, product.SKU, gen.Label})
	}
	if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
		log.Fatal(err)
	}
}
