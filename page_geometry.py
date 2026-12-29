"""All crop coordinates use upright pages and half-open pixel intervals."""
import math


def scale(value, source_size, output_size):
    if source_size <= 0 or output_size <= 0:
        raise ValueError("invalid page size")
    return max(0, min(output_size, value*output_size/source_size))


def vertical_bounds(top, bottom, reference, actual):
    if not 0 <= top < bottom <= reference:
        raise ValueError("invalid crop")
    return math.floor(scale(top, reference, actual)), math.ceil(scale(bottom, reference, actual))


def pdf_point(x,y,width,height,rotation,output_size):
    # PDF coordinates relative to the unrotated crop box, with bottom-left origin.
    y=height-y
    if rotation==90:
        x,y,width,height=height-y,x,height,width
    elif rotation==180:
        x,y=width-x,height-y
    elif rotation==270:
        x,y,width,height=y,width-x,height,width
    elif rotation!=0:
        raise ValueError("expected a right angle")
    return round(scale(x,width,output_size[0])), round(scale(y,height,output_size[1]))
