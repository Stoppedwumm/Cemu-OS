#pragma once

#include <cstdint>
#include <optional>
#include <vector>

namespace ConsoleGamePad
{
struct Input
{
	uint16_t buttons{};
	int16_t sticks[4]{};
	uint16_t triggers[2]{};
	bool touching{};
	uint16_t x{}, y{};
};

// Enabled by the console session using a socket in its private runtime directory.
bool Enabled();
bool Start();
bool WantsFrame();
void PublishFrame(const std::vector<uint8_t>& rgb, int width, int height);
std::optional<Input> ReadInput();
}
