"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse

from chicago_air_quality.collection.stations import get_station_data

def main():
    # parse command-line arguments and call the function with the bbox argument
    parser = argparse.ArgumentParser(description="Find candidate Chicago-area PM2.5 sensors")
    parser.add_argument("-b", "--bbox", type = str, default = "-87.95,41.64,-87.50,42.03",
                        help="Search rectangle: west,south,east,north (includes nearby suburbs by default)")
    
    args = parser.parse_args()
    
    get_station_data(args.bbox)


if __name__ == "__main__":
    main()
