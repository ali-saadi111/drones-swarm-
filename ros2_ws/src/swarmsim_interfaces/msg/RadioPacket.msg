# One radio message between drones (or drone <-> ground). Sent on /drone_N/radio/tx, delivered by
# the comms relay on /drone_M/radio/rx. The relay fills nothing in: what you send is what arrives.
string src                       # sender, e.g. "drone_3"
string dst                       # "all" (broadcast) or one receiver, e.g. "drone_1"
uint32 seq                       # sender's counter, for loss / duplicate checks
builtin_interfaces/Time stamp    # when the sender handed it to its radio (sim time)
uint8[] payload                  # application data; its length counts against bandwidth
