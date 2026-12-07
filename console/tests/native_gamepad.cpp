#include "Common/ConsoleGamePad.h"

#include <chrono>
#include <thread>

int main()
{
	using namespace std::chrono_literals;
	if (!ConsoleGamePad::Enabled() || !ConsoleGamePad::Start())
		return 1;

	const auto end = std::chrono::steady_clock::now() + 10s;
	while (std::chrono::steady_clock::now() < end)
	{
		auto input = ConsoleGamePad::ReadInput();
		if (input && input->buttons == 0x2101 && input->sticks[0] == -32768 &&
		    input->sticks[3] == 32767 && input->triggers[1] == 21500 &&
		    input->touching && input->x == 4096 && input->y == 65535 &&
		    ConsoleGamePad::WantsFrame())
		{
			// A 1x1 source also exercises the fixed-size raw video conversion.
			ConsoleGamePad::PublishFrame({255, 0, 0}, 1, 1);
		}
		std::this_thread::sleep_for(2ms);
	}
}
