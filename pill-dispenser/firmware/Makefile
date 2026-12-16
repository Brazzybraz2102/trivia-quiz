CXX ?= g++
CXXFLAGS = -std=c++11 -Wall -Wextra -Werror -Idispenser

test: build/test_logic
	./build/test_logic

build/test_logic: test/test_logic.cpp dispenser/dispenser_logic.cpp dispenser/dispenser_logic.h
	mkdir -p build
	$(CXX) $(CXXFLAGS) -o $@ test/test_logic.cpp dispenser/dispenser_logic.cpp

clean:
	rm -rf build

.PHONY: test clean
