#include "ConsoleGamePad.h"

#ifdef __linux__
#include <algorithm>
#include <array>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <thread>

#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

namespace ConsoleGamePad
{
namespace
{
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;
constexpr int kWidth = 640;
constexpr int kHeight = 360;
constexpr size_t kPacketSize = 19;
using Frame = std::vector<uint8_t>;

uint16_t DecodeWord(const uint8_t* bytes)
{
	return (uint16_t(bytes[0]) << 8) | bytes[1];
}

const char* SocketPath()
{
	static const char* const path = std::getenv("CEMU_OS_GAMEPAD_SOCKET");
	return path && *path ? path : nullptr;
}

class GamePadServer
{
public:
	~GamePadServer()
	{
		if (m_worker.joinable())
		{
			m_worker.request_stop();
			m_worker.join();
		}
		if (m_listener >= 0)
			close(m_listener);
		if (m_bound)
			unlink(SocketPath());
	}

	bool Start()
	{
		sockaddr_un address{};
		address.sun_family = AF_UNIX;
		const auto length = std::strlen(SocketPath());
		if (length >= sizeof(address.sun_path))
			return false;
		std::memcpy(address.sun_path, SocketPath(), length + 1);
		m_listener = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
		if (m_listener < 0 || bind(m_listener, reinterpret_cast<sockaddr*>(&address), sizeof(address)) < 0)
			return false;
		m_bound = true;
		if (chmod(SocketPath(), S_IRUSR | S_IWUSR) < 0 || listen(m_listener, 1) < 0)
			return false;
		m_worker = std::jthread([this](std::stop_token stop) { Run(stop); });
		return true;
	}

	bool WantsFrame()
	{
		if (!m_connected)
			return false;
		const auto now = Clock::now();
		if (now < m_nextFrame)
			return false;
		m_nextFrame = now + 33ms;
		return true;
	}

	void PublishFrame(const Frame& rgb, int width, int height)
	{
		if (width <= 0 || height <= 0 || rgb.size() != size_t(width) * height * 3)
			return;
		Frame result(kWidth * kHeight * 3);
		for (int y = 0; y < kHeight; ++y)
		{
			const auto* row = rgb.data() + size_t(y * height / kHeight) * width * 3;
			for (int x = 0; x < kWidth; ++x)
				std::memcpy(result.data() + (y * kWidth + x) * 3, row + x * width / kWidth * 3, 3);
		}
		std::scoped_lock lock(m_mutex);
		if (m_connected)
			m_latestFrame = std::move(result);
	}

	std::optional<Input> ReadInput()
	{
		std::scoped_lock lock(m_mutex);
		if (!m_connected)
			return std::nullopt;
		auto input = m_input;
		if (!input.touching && m_tap)
		{
			input.touching = true;
			input.x = m_tap->x;
			input.y = m_tap->y;
		}
		m_tap.reset();
		return input;
	}

private:
	void Receive(const std::array<uint8_t, kPacketSize>& bytes)
	{
		Input input{};
		input.buttons = DecodeWord(bytes.data());
		for (int i = 0; i < 4; ++i)
			input.sticks[i] = static_cast<int16_t>(DecodeWord(bytes.data() + 2 + i * 2));
		for (int i = 0; i < 2; ++i)
			input.triggers[i] = DecodeWord(bytes.data() + 10 + i * 2);
		input.touching = bytes[14] != 0;
		input.x = DecodeWord(bytes.data() + 15);
		input.y = DecodeWord(bytes.data() + 17);
		std::scoped_lock lock(m_mutex);
		if (input.touching && !m_input.touching)
			m_tap = input;
		m_input = input;
		m_connected = true;
	}

	void Serve(int client, std::stop_token stop)
	{
		std::array<uint8_t, kPacketSize> packet{};
		size_t received = 0;
		Frame frame;
		size_t sent = 0;
		auto lastInput = Clock::now();
		while (!stop.stop_requested() && Clock::now() - lastInput < 3s)
		{
			if (sent == frame.size())
			{
				std::scoped_lock lock(m_mutex);
				frame = std::move(m_latestFrame);
				m_latestFrame.clear();
				sent = 0;
			}
			pollfd fd{client, short(POLLIN | (frame.empty() ? 0 : POLLOUT)), 0};
			if (poll(&fd, 1, 10) < 0 || (fd.revents & (POLLERR | POLLHUP | POLLNVAL)))
				break;
			if (fd.revents & POLLIN)
			{
				const auto count = recv(client, packet.data() + received, packet.size() - received, 0);
				if (count <= 0)
					break;
				received += count;
				if (received == packet.size())
				{
					Receive(packet);
					lastInput = Clock::now();
					received = 0;
				}
			}
			if (fd.revents & POLLOUT)
			{
				const auto count = send(client, frame.data() + sent, frame.size() - sent, MSG_NOSIGNAL);
				if (count < 0 && errno != EAGAIN && errno != EWOULDBLOCK)
					break;
				if (count > 0)
					sent += count;
			}
		}

		std::scoped_lock lock(m_mutex);
		m_connected = false;
		m_input = {};
		m_tap.reset();
		m_latestFrame.clear();
	}

	void Run(std::stop_token stop)
	{
		while (!stop.stop_requested())
		{
			pollfd fd{m_listener, POLLIN, 0};
			if (poll(&fd, 1, 100) <= 0)
				continue;
			const int client = accept4(m_listener, nullptr, nullptr, SOCK_NONBLOCK | SOCK_CLOEXEC);
			if (client >= 0)
			{
				Serve(client, stop);
				close(client);
			}
		}
	}

	int m_listener{-1};
	bool m_bound{};
	std::jthread m_worker;
	std::atomic_bool m_connected{};
	Clock::time_point m_nextFrame{};
	std::mutex m_mutex;
	Input m_input;
	std::optional<Input> m_tap;
	Frame m_latestFrame;
};

GamePadServer& Server()
{
	static GamePadServer server;
	return server;
}
}

bool Enabled() { return SocketPath() != nullptr; }
bool Start() { return !Enabled() || Server().Start(); }
bool WantsFrame() { return Enabled() && Server().WantsFrame(); }
void PublishFrame(const std::vector<uint8_t>& rgb, int width, int height) { Server().PublishFrame(rgb, width, height); }
std::optional<Input> ReadInput() { return Enabled() ? Server().ReadInput() : std::nullopt; }
}

#else
namespace ConsoleGamePad
{
bool Enabled() { return false; }
bool Start() { return true; }
bool WantsFrame() { return false; }
void PublishFrame(const std::vector<uint8_t>&, int, int) {}
std::optional<Input> ReadInput() { return std::nullopt; }
}
#endif
